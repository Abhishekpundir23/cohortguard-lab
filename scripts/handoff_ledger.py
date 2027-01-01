"""Check the successful broker calls against one committed handoff ledger.

A recorded observation survives cancellation, even when the broker never
touched the source. Only the separate caller trace can attest to that handoff.
"""

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from cohortguard.deadline import check
from cohortguard.temporal_audit import AuditError, audit_snapshot
from .route_ledger import _GRANTS, _TARGETS, _payload


def _reconcile(db, jobs, actions, small):
    check(type(small) is bool and len(jobs) == 6, "invalid workload")
    for group, mib, due in jobs:
        check(group in ("X", "Y") and type(mib) is int and mib in (4, 6, 8)
              and type(due) is int and due > 0, "invalid report specification")

    # The temporal audit binds every event to the materialized rows, including
    # each epoch's exposures, frozen sources, job usage and exact effect bytes.
    audit = audit_snapshot(db)
    check(audit["status"] == "ok", "disputed handoff ledger")
    events = iter(db.execute("SELECT sequence,kind,data FROM authority_events ORDER BY sequence"))

    def take(kind, **expected):
        sequence, actual, raw = next(events, (None, None, None))
        check(actual == kind, f"expected {kind}, found {actual} at event {sequence}")
        data = json.loads(raw)
        for key, value in expected.items():
            check(data[key] == value, f"wrong {key} at event {sequence}")
        return data

    for name in _GRANTS:
        take("register", job_id=name, tenant="tenant", destination="report-store",
             byte_budget=100000, max_releases=10, expires_at=None)

    active, recipes, captured, released = {}, {}, {}, {}
    revoked, observed = set(), set()
    previous = 0
    for action in actions:
        kind, *args, begin, end = action
        check(type(begin) is int and type(end) is int and previous <= begin <= end,
              "invalid or overlapping mutation intervals")
        previous = end
        if kind == "revoke":
            name, = args
            check(name in _GRANTS and not released, "unknown or late withdrawal")
            if name not in revoked:  # Repeated successful withdrawal has no second event.
                take("revoke", job_id=name)
                revoked.add(name)
            continue

        i, epoch, route = args
        check(type(i) is int and 0 <= i < 6 and type(epoch) is int and epoch > 0
              and route in ("V", "D"), "invalid worker or route")
        pair = (i, epoch)
        target, artifact = _TARGETS[i], f"q{i}-{epoch}"
        worker = dict(worker_id=f"slot-{i}", epoch=epoch)
        group, mib, _ = jobs[i]
        if kind == "start":
            check(i not in active and pair not in recipes, "unfinished or repeated epoch")
            take("start", **worker)
            active[i] = epoch
            recipes[pair] = route
            continue

        check(recipes.get(pair) == route, "missing epoch or changed recipe")
        if kind == "commit":
            check(artifact in captured and i not in released, "missing capture or duplicate release")
            event = take("commit", artifact_id=artifact, effect_id=f"q{i}", destination="report-store")
            check(begin <= event["checked_at"] <= end, "release outside call")
            released[i] = artifact
            continue

        check(active.get(i) == epoch, "inactive epoch")
        if kind == "observe":
            check(pair not in observed, "duplicate observation")
            times = [take("read", job_id=name, **worker)["checked_at"]
                     for name in (target, "DATA", route + group)]
            check(len(set(times)) == 1 and begin <= times[0] <= end, "invalid observation time")
            observed.add(pair)
        elif kind == "capture":
            check(pair in observed and artifact not in captured, "invalid capture")
            event = take("capture", artifact_id=artifact, job_id=target, **worker)
            check(begin <= event["captured_at"] <= end, "capture outside call")
            payload, = db.execute("SELECT payload FROM escrow_artifacts WHERE artifact_id=?",
                                  (artifact,)).fetchone()
            check(payload == _payload(i, 1 if small else mib), f"wrong report bytes for {artifact}")
            captured[artifact] = len(payload)
        else:
            check(kind == "retire", "unexpected broker operation")
            take("retire", **worker)
            del active[i]

    check(not active and next(events, None) is None, "unfinished worker or trailing events")
    check(dict(db.execute("SELECT job_id, revoked FROM jobs")) ==
          {name: int(name in revoked) for name in _GRANTS}, "withdrawal mismatch")
    # This fixture settles all withdrawals before its first successful release.
    eligible = {i for i, (group, _, _) in enumerate(jobs)
                if _TARGETS[i] not in revoked and "DATA" not in revoked
                and not {"V" + group, "D" + group}.issubset(revoked)}
    check(released.keys() == eligible, "missing or forbidden release")
    released_bytes = sum(captured[name] for name in released.values())
    return dict(allowed=sum(1 << i for i in eligible), captures=len(captured),
                observations=len(observed), denied_bytes=sum(captured.values()) - released_bytes,
                released_bytes=released_bytes)


def verify_ledger(path, spec, actions, small=False):
    """Reconcile serialized mutations in a single read-only snapshot."""
    try:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            return _reconcile(db, spec["jobs"], actions, small)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError, OverflowError) as error:
        raise AuditError(f"{Path(path).parent.name}: {error}") from error
