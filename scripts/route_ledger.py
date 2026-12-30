"""Reconstruct report recipes and authorized effects independently of the planner.

A refusal leaves no authority event. Returned attempts include expected refusals
so the caller can compare them with the separate service trace.
"""

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from cohortguard.deadline import check
from cohortguard.temporal_audit import AuditError, audit_snapshot


_TARGETS = "ABCDEF"
_GRANTS = (*_TARGETS, "DATA", "VX", "VY", "DX", "DY")
_OTHER = {"V": "D", "D": "V"}


def _payload(i, mib):
    # Multiplication by 17 permutes the first 251 residues modulo 251.
    # The final five cents values are i+2, i+19, ..., i+70, without wrapping.
    block_total = 251 * 252 // 2 + 5 * (i + 2) + 17 * 10
    count = mib * 1048576
    report = dict(customer=_TARGETS[i], snapshot="s1", count=count,
                  total=block_total * (count // 256))
    return json.dumps(report, sort_keys=True).encode()


def _reconcile(db, spec, plan, order, small):
    jobs, changes = spec["jobs"], spec["changes"]
    routes, spare = plan
    check(type(small) is bool and len(jobs) == 6, "invalid workload")
    for group, mib, due in jobs:
        check(group in ("X", "Y") and type(mib) is int and mib in (4, 6, 8)
              and type(due) is int, "invalid report specification")
    check(isinstance(routes, str) and len(routes) == 6 and set(routes) <= _OTHER.keys()
          and type(spare) is int and -1 <= spare < 6, "invalid route plan")
    check(all(type(i) is int for i in order) and sorted(order) == list(range(6)),
          "invalid service order")
    revoked = set(changes)
    check(revoked.issubset(_GRANTS) and len(revoked) == len(changes), "invalid withdrawals")

    # Reconcile every materialized table, including capture-to-effect bindings,
    # source quotas and the payload bytes copied into each committed effect.
    audit = audit_snapshot(db)
    check(audit["status"] == "ok", "disputed history")
    events = iter(db.execute("SELECT sequence,kind,data FROM authority_events ORDER BY sequence"))

    def take(kind, **expected):
        seq, actual, raw = next(events, (None, None, None))
        check(actual == kind, f"expected {kind}, found {actual} at event {seq}")
        data = json.loads(raw)
        for key, value in expected.items():
            check(data[key] == value, f"wrong {key} in {kind} at event {seq}")

    def capture(i, kind, route):
        group, mib, _ = jobs[i]
        target, artifact = _TARGETS[i], f"q{i}-{kind}"
        worker = dict(worker_id=f"slot-{i}", epoch=1 if kind == "original" else 2)
        reads = (target, "DATA", route + group)
        take("start", **worker)
        for source in reads:
            take("read", **worker, job_id=source)
        take("capture", **worker, job_id=target, artifact_id=artifact)
        take("retire", **worker)
        sources = {s for s, in db.execute(
            "SELECT source_job_id FROM escrow_sources WHERE artifact_id=?", (artifact,))}
        check(sources == set(reads), f"wrong sources for {artifact}")
        payload, = db.execute("SELECT payload FROM escrow_artifacts WHERE artifact_id=?",
                              (artifact,)).fetchone()
        check(payload == _payload(i, 1 if small else mib), f"wrong report bytes for {artifact}")
        return sources

    for name in _GRANTS:
        take("register", job_id=name, tenant="tenant", destination="report-store",
             byte_budget=100000, max_releases=10, expires_at=None)
    origins = {(i, "original"): capture(i, "original", route)
               for i, route in enumerate(routes)}
    if spare >= 0:
        origins[spare, "spare"] = capture(spare, "spare", _OTHER[routes[spare]])
    for source in changes:
        take("revoke", job_id=source)

    attempts = []
    for i in order:
        group = jobs[i][0]
        route = routes[i]
        kind = "original"
        alternate = _OTHER[route]
        if i == spare and route + group in revoked and alternate + group not in revoked:
            kind, route = "spare", alternate
        if not origins[i, kind].isdisjoint(revoked):
            attempts.append((i, kind, route, "source_revoked"))
            if not {_TARGETS[i], "DATA", alternate + group}.isdisjoint(revoked):
                continue
            kind, route = "retry", alternate
            capture(i, kind, route)
        take("commit", artifact_id=f"q{i}-{kind}", effect_id=f"q{i}", destination="report-store")
        attempts.append((i, kind, route, "committed"))

    check(next(events, None) is None, "unexpected extra ledger events")
    legitimate = {f"q{i}" for i, (group, _, _) in enumerate(jobs)
                  if _TARGETS[i] not in revoked and "DATA" not in revoked
                  and not {"D" + group, "V" + group}.issubset(revoked)}
    actual = {entry["effect_id"] for entry in audit["effects"]}
    check(actual == legitimate, f"missing {legitimate - actual}, forbidden {actual - legitimate}")
    return attempts


def verify_ledger(path, spec, plan, order, small=False):
    """Check one read-only ledger against the offered jobs, plan and dispatch order."""
    try:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            return _reconcile(db, spec, plan, order, small)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError) as error:
        raise AuditError(f"{Path(path).parent.name}: {error}") from error
