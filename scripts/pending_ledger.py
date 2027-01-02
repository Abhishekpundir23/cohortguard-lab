"""Reconcile successful transactions for the concurrent publisher experiment.

Use the writer's [acquired, executed] intervals. Calls and acknowledgements
can overlap, so they cannot order the releases around a withdrawal. Denied
calls and pending choices are checked separately in the caller replay.
"""

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from cohortguard.deadline import check
from cohortguard.temporal_audit import AuditError, audit_snapshot
from .route_ledger import _GRANTS, _TARGETS, _payload


def _reconcile(db, spec, actions, small):
    jobs = spec["jobs"]
    check(type(small) is bool and len(jobs) == 6, "invalid workload")
    for group, mib, due in jobs:
        check(group in ("X", "Y") and type(mib) is int and mib in (4, 6, 8)
              and type(due) is int and due > 0, "invalid report specification")

    # The temporal audit binds every event to the materialized rows, including
    # each epoch's exposures, frozen sources, job usage and exact effect bytes.
    audit = audit_snapshot(db)
    check(audit["status"] == "ok", "disputed publisher ledger")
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
    revoked, origins = set(), {}
    previous = before = 0
    for action in actions:
        kind, *args, begin, end = action
        check(type(begin) is int and type(end) is int and previous <= begin <= end,
              "invalid or overlapping mutation intervals")
        previous = end
        if kind == "revoke":
            name, = args
            check(not revoked and name in ("A", "VX", "VY", "DX", "DY"),
                  "unknown or repeated withdrawal")
            take("revoke", job_id=name)
            # Temporal authorization permits earlier use of a then-live grant.
            # This experiment is stricter: only disjoint effects may go first.
            check(all(name not in origins[artifact] for artifact in released.values()),
                  "earlier release depended on the withdrawn grant")
            before = sum(1 << i for i in released)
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
            check(revoked.isdisjoint(origins[artifact]), "release from revoked origin")
            event = take("commit", artifact_id=artifact, effect_id=f"q{i}", destination="report-store")
            check(begin <= event["checked_at"] <= end, "release outside call")
            released[i] = artifact
            continue

        check(active.get(i) == epoch, "inactive epoch")
        if kind == "observe":
            check(artifact not in origins, "duplicate observation")
            origins[artifact] = (target, "DATA", route + group)
            check(revoked.isdisjoint(origins[artifact]), "observation from revoked origin")
            times = [take("read", job_id=name, **worker)["checked_at"]
                     for name in origins[artifact]]
            check(len(set(times)) == 1 and begin <= times[0] <= end, "invalid observation time")
        elif kind == "capture":
            check(artifact in origins and artifact not in captured, "invalid capture")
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
    if "changes" in spec:
        check(list(spec["changes"]) == list(revoked), "withdrawal differs from schedule")
    eligible = {i for i, (group, _, _) in enumerate(jobs)
                if _TARGETS[i] not in revoked and "DATA" not in revoked
                and not {"V" + group, "D" + group}.issubset(revoked)}
    check(released.keys() == eligible, "missing or forbidden release")
    check({row["effect_id"]: row["artifact_id"] for row in audit["effects"]} ==
          {f"q{i}": artifact for i, artifact in released.items()}, "effect mismatch")
    released_bytes = sum(captured[name] for name in released.values())
    return dict(allowed=sum(1 << i for i in eligible), captures=len(captured),
                observations=len(origins), denied_bytes=sum(captured.values()) - released_bytes,
                released_bytes=released_bytes, before=before)


def verify_ledger(path, spec, actions, small=False):
    """Reconcile serialized mutations in a single read-only snapshot."""
    try:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            return _reconcile(db, spec, actions, small)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError, OverflowError) as error:
        raise AuditError(f"{Path(path).parent.name}: {error}") from error
