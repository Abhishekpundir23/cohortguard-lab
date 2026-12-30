"""Reconcile the exact source recipes and store effects of one spare-copy case.

Only successful mutations appear in the ledger. The returned attempts include
expected refusals for comparison with the separate caller trace. Sequence proves
event order within this snapshot, not when replies reached the caller.
"""

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from cohortguard.deadline import check
from cohortguard.temporal_audit import AuditError, audit_snapshot
from .drain_inputs import SOURCES, TARGETS
from .placement_replay import _value


def _reconcile(db, spec, selected, size):
    # This checks sequence continuity, provenance, quotas and all materialized
    # tables, including the exact binding from each stored effect to its bytes.
    check(audit_snapshot(db)["status"] == "ok", "disputed history")
    events = iter(db.execute("SELECT kind,data FROM authority_events ORDER BY sequence"))

    def take(kind, **fields):
        actual, raw = next(events, (None, None))
        check(actual == kind, f"expected {kind}, found {actual}")
        data = json.loads(raw)
        check(all(data[key] == value for key, value in fields.items()), f"wrong {kind} binding")

    jobs, changes = spec["jobs"], spec["changes"]
    check(len(jobs) == len(TARGETS) and spec["profile"] in ("incidental", "required"),
          "invalid report profile")
    auxiliaries = [job[0] for job in jobs]
    required = set()
    if spec["profile"] == "required":
        required = {auxiliaries.index(source) for source in "XY"}
    if selected is not None:
        check(type(selected) is int and 0 <= selected < len(jobs)
              and auxiliaries[selected] in ("X", "Y") and selected not in required
              and spec["rule"] not in ("isolated", "reactive"), "invalid spare")

    def capture(i, kind):
        aux, passes, _, _ = jobs[i]
        task, target = f"q{i}", TARGETS[i]
        artifact = f"{task}-{kind}"
        original = kind == "original"
        worker = dict(worker_id=f"slot-{i}", epoch=1 if original else 2)
        reads = [target]
        if original and aux and (i in required or spec["rule"] != "isolated"):
            reads.insert(0, aux)
        take("start", **worker)
        for source in reads:
            take("read", **worker, job_id=source)
        take("capture", **worker, artifact_id=artifact, job_id=target)
        take("retire", **worker)
        sources = {s for s, in db.execute(
            "SELECT source_job_id FROM escrow_sources WHERE artifact_id=?", (artifact,))}
        check(sources == set(reads), f"wrong sources for {artifact}")
        context = _value(aux, 1, size) if i in required else None
        report = dict(task_id=task, source=target, value=_value(target, passes, size), context=context)
        payload, = db.execute("SELECT payload FROM escrow_artifacts WHERE artifact_id=?",
                              (artifact,)).fetchone()
        check(payload == json.dumps(report, sort_keys=True).encode(), f"wrong bytes for {artifact}")
        return sources

    for source in SOURCES:
        take("register", job_id=source, tenant="tenant", destination="report-store",
             byte_budget=100000, max_releases=10, expires_at=None)
    origins = [capture(i, "original") for i in range(len(jobs))]
    if selected is not None:
        origins[selected] = capture(selected, "spare")
    for source in changes:
        take("revoke", job_id=source)

    def deadline(i):
        label = jobs[i][3]
        return (label - 3) * 6573334 if label <= 16 else (label - 11) * 6573334 + 149408167

    attempts, retries = [], []
    for i in sorted(range(len(jobs)), key=lambda k: (deadline(k), k)):
        kind = "spare" if i == selected else "original"
        if origins[i].isdisjoint(changes):
            take("commit", artifact_id=f"q{i}-{kind}", effect_id=f"q{i}", destination="report-store")
            attempts.append((i, kind, "committed"))
        else:
            attempts.append((i, kind, "source_revoked"))
            if TARGETS[i] not in changes and i not in required:
                retries.append(i)
    for i in retries:
        capture(i, "retry")
        take("commit", artifact_id=f"q{i}-retry", effect_id=f"q{i}", destination="report-store")
        attempts.append((i, "retry", "committed"))
    check(next(events, None) is None, "unexpected extra ledger events")
    return attempts


def verify_ledger(path, spec, selected, size):
    """Check the caller's independently selected spare against a read-only ledger."""
    try:
        check(type(size) is int and size in (1, 4096), "wrong input size")
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            return _reconcile(db, spec, selected, size)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError) as error:
        raise AuditError(f"{Path(path).parent.name}: {error}") from error
