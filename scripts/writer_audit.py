"""Join observed writer intervals to an independently replayed live ledger.

Run after live_replay.verify_case. It checks the initial grants and captures,
source sets, effects and decisions. This pass also places refused operations
in writer acquisition order, even though they have no ledger sequence.
"""

from collections import defaultdict, deque
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from cohortguard.deadline import check
from cohortguard.temporal_audit import AuditError
from .drain_inputs import SOURCES, TARGETS


_STAGES = ("arrival", "admit", "begin", "acquired", "executed", "committed", "closed", "released")


def _calls(trace):
    lanes = {"service": deque(), "grant": deque()}
    for row in trace["changes"]:
        lanes["grant"].append((row["invoked_ns"], row["returned_ns"], "revoke",
                               None, dict(job_id=row["source"])))
    for action in trace["actions"]:
        i, retry = action["i"], action["retry"]
        worker = dict(worker_id=f"slot-{i}", epoch=retry + 1)
        artifact = f"q{i}-{retry}"
        fields = dict(start=worker, retire=worker, read=dict(worker, job_id=TARGETS[i]),
                      capture=dict(worker, job_id=TARGETS[i], artifact_id=artifact),
                      store=dict(effect_id=f"q{i}", artifact_id=artifact))
        for op, start, end, reason in action["calls"]:
            if op not in ("scan", "record"):
                kind = "commit" if op == "store" else op
                lanes["service"].append((start, end, kind, reason, fields[op]))
    return lanes


def _join(mode, trace, txs):
    check(mode in ("native", "fifo") and isinstance(txs, list), "unexpected writer panel")
    lanes = _calls(trace)
    last_arrival = last_release = 0
    bound = []
    for ticket, tx in enumerate(txs):
        check(isinstance(tx, dict) and set(tx) == {"lane", "ticket", *_STAGES}
              and type(tx["ticket"]) is int and tx["ticket"] == ticket, "invalid writer ticket")
        lane = tx["lane"]
        check(lane in lanes and lanes[lane], "unmatched writer transaction")
        start, end, kind, reason, fields = lanes[lane].popleft()
        times = [tx[k] for k in _STAGES]
        check(all(type(t) is int for t in times) and times == sorted(times)
              and max(0, start, last_arrival) <= tx["arrival"] and tx["released"] <= end,
              "invalid writer interval")
        expected = max(last_release, tx["arrival"]) if mode == "fifo" else tx["arrival"]
        check(tx["admit"] == expected, "incorrect admission or FIFO bypass")
        bound.append((tx, kind, reason, fields))
        last_arrival, last_release = tx["arrival"], tx["released"]
    check(not any(lanes.values()), "missing writer transaction")
    return bound


def _reconcile(db, spec, bound):
    # The initial fixture has one grant per source and a start, target read,
    # optional auxiliary read, capture and retirement for each original.
    prepared = len(SOURCES) + sum(4 + (job[0] is not None) for job in spec["jobs"])
    events = iter(db.execute("SELECT kind,data FROM authority_events "
                             "WHERE sequence > ? ORDER BY sequence", (prepared,)))
    origins = defaultdict(set)
    for artifact, source in db.execute("SELECT artifact_id,source_job_id FROM escrow_sources"):
        origins[artifact].add(source)
    withdrawn = set()
    previous = None
    for tx, kind, reason, fields in sorted(bound, key=lambda row: row[0]["acquired"]):
        if previous is not None:
            # A writer can acquire after SQLite releases the lock but before
            # the previous Python commit call returns. Bodies cannot overlap.
            check(previous["executed"] <= tx["acquired"], "overlapping writer bodies")
            if spec["mode"] == "native" and previous["lane"] != tx["lane"]:
                check(previous["acquired"] < tx["acquired"], "ambiguous writer order")
        previous = tx
        if kind == "revoke":
            withdrawn.add(fields["job_id"])
        elif kind == "read":
            denied = fields["job_id"] in withdrawn
            check(reason == ("revoked" if denied else "allowed"), "read contradicts grant history")
            if denied:
                continue
        elif kind == "commit":
            sources = origins[fields["artifact_id"]]
            check(sources, "missing stored origins")
            denied = bool(sources & withdrawn)
            check(reason == ("source_revoked" if denied else "committed"),
                  "store contradicts grant history")
            if denied:
                continue

        event = next(events, None)
        check(event is not None and event[0] == kind, "mutation outside writer order")
        data = json.loads(event[1])
        check(all(data[k] == v for k, v in fields.items()), "mutation identity mismatch")
        if kind in ("read", "capture", "commit"):
            tick = data["captured_at" if kind == "capture" else "checked_at"]
            check(tx["acquired"] <= tick <= tx["executed"], "controller clock outside writer body")
    check(next(events, None) is None, "mutation without writer transaction")


def audit(path, spec, trace, txs):
    """Check every measured writer transaction against its call and effect."""
    try:
        bound = _join(spec["mode"], trace, txs)
        uri = (Path(path) / "ledger.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            _reconcile(db, spec, bound)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        raise AuditError(f"{Path(path).name}: {exc}") from exc
