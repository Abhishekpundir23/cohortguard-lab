"""Reconcile a live report run with its read-only SQLite snapshot.

A grant change can take effect while its caller is waiting to return.
Use the ledger order and call intervals, never the inbox time, for authority.
"""

from collections import deque
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from cohortguard.deadline import check
from cohortguard.temporal_audit import AuditError, audit_snapshot
from .drain_inputs import SOURCES, TARGETS
from .eviction_replay import _capture


def _reconcile(db, spec, trace, size):
    check(audit_snapshot(db)["status"] == "ok", "disputed history")
    events = deque((kind, json.loads(data)) for kind, data in db.execute(
        "SELECT kind,data FROM authority_events ORDER BY sequence"))
    check(len(trace["changes"]) == len(spec["changes"]), "missing publication")
    changes = deque(zip(spec["changes"], trace["changes"], strict=True))
    previous_publication = earliest = 0
    withdrawn = {}
    refusals = []

    def advance(start, end):
        # The earliest feasible placement leaves maximal room for later events.
        # An internal clock sample pins the operation inside its transaction.
        nonlocal earliest
        earliest = max(earliest, start)
        check(earliest <= end, "ledger order contradicts call intervals")

    def synchronize():
        nonlocal previous_publication
        while events and events[0][0] == "revoke":
            _, data = events.popleft()
            check(changes, "unexpected withdrawal")
            (source, due), row = changes.popleft()
            check(data["job_id"] == row["source"] == source and due == row["scheduled_ns"],
                  "wrong grant change")
            begin, end, published = row["invoked_ns"], row["returned_ns"], row["published_ns"]
            check(all(type(t) is int for t in (row["scheduled_ns"], begin, end, published))
                  and max(due, previous_publication) <= begin <= end <= published,
                  "inconsistent publication times")
            advance(begin, end)
            withdrawn[source] = earliest
            previous_publication = published

        # Refusals make no mutation. Before the next service mutation, at least
        # one dependency must have been revocable by each refusal's return.
        # A later change in this same gap need not precede the refusal.
        for sources, end in refusals:
            check(any(s in withdrawn and withdrawn[s] <= end for s in sources),
                  "refusal lacks a preceding withdrawal")
        refusals.clear()

    def take(kind, begin=0, end=0, **fields):
        synchronize()
        check(events, f"missing {kind}")
        actual, data = events.popleft()
        check(kind == actual and all(data[k] == v for k, v in fields.items()), f"wrong {kind}")
        tick = data.get("checked_at", data.get("captured_at"))
        if tick is None:
            advance(begin, end)
        else:
            check(tick == int(tick) and begin <= tick <= end, f"{kind} outside its call")
            advance(tick, tick)

    for source in SOURCES:
        take("register", job_id=source, tenant="tenant", destination="report-store",
             byte_budget=100000, max_releases=10, expires_at=None)
    for i, target in enumerate(TARGETS):
        aux, passes, _, _ = spec["jobs"][i]
        worker = dict(worker_id=f"slot-{i}", epoch=1)
        take("start", **worker)
        origins = [target] if aux is None else [aux, target]
        for source in origins:
            take("read", **worker, job_id=source)
        take("capture", **worker, job_id=target, artifact_id=f"q{i}-0")
        _capture(db, f"q{i}-0", f"q{i}", target, passes, size, set(origins))
        take("retire", **worker)

    last = 0
    for action in trace["actions"]:
        i, retry = action["i"], action["retry"]
        aux, passes, _, _ = spec["jobs"][i]
        target, task, artifact = TARGETS[i], f"q{i}", f"q{i}-{retry}"
        worker = dict(worker_id=f"slot-{i}", epoch=2)
        for op, start, end, reason in action["calls"]:
            check(type(start) is type(end) is int and last <= start <= end, "overlapping service")
            last = end
            if op in ("start", "retire"):
                take(op, start, end, **worker)
            elif op == "read":
                if reason == "revoked":
                    refusals.append(({target}, end))
                else:
                    check(reason == "allowed", "unexpected read result")
                    take("read", start, end, **worker, job_id=target)
            elif op == "capture":
                take("capture", start, end, **worker, job_id=target, artifact_id=artifact)
                _capture(db, artifact, task, target, passes, size, {target})
            elif op == "store":
                if reason == "source_revoked":
                    origins = {target} if retry or aux is None else {target, aux}
                    refusals.append((origins, end))
                else:
                    check(reason == "committed", "unexpected store result")
                    take("commit", start, end, effect_id=task, artifact_id=artifact,
                         destination="report-store")
            else:
                check(op in ("scan", "record"), "unexpected service call")
    synchronize()
    check(not events and not changes, "extra ledger event or missing withdrawal")


def verify_ledger(path, spec, trace, size):
    """The caller separately checks decisions, views and allowed call sequences."""
    try:
        check(type(size) is int and size in (1, 4096), "wrong input size")
        uri = (Path(path) / "ledger.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            _reconcile(db, spec, trace, size)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        raise AuditError(f"{Path(path).name}: {exc}") from exc
