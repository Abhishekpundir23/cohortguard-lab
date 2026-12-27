"""Read-only reconciliation of placement traces, logical outcomes and SQLite effects."""

import argparse
from collections import Counter, deque
from contextlib import closing
from functools import lru_cache
import json
from pathlib import Path
import sqlite3

from cohortguard.deadline import check
from cohortguard.report_fixture import compute_report, make_fixture
from cohortguard.resources import summarize
from cohortguard.temporal_audit import AuditError, audit_snapshot
from .placement_fixture import registry
from .placement_oracle import simulate


@lru_cache(maxsize=16)
def _value(source, work, size):
    # Only the verifier reuses computed aggregates across independent cases.
    return compute_report(make_fixture(source, size), work)


def _history(db, names, change):
    check(audit_snapshot(db)["status"] == "ok", "disputed history")
    grants = db.execute("SELECT job_id,tenant,destination,byte_budget,max_releases,expires_at FROM jobs")
    check(set(grants) == {(s, "tenant", "report-store", 100000, 10, None) for s in names},
          "unexpected grants")
    events, withdrawals = deque(), []
    for seq, kind, data in db.execute("SELECT sequence,kind,data FROM authority_events ORDER BY sequence"):
        fields = json.loads(data)
        if seq <= len(names):
            check(kind == "register", "grant setup incomplete")
        elif kind == "revoke":
            withdrawals.append(fields["job_id"])
        else:
            events.append((seq, kind, fields, bool(withdrawals)))
    check(withdrawals == ([change[0]] if change else []), "wrong withdrawal")
    return events


def _matches(row, expected):
    # JSON booleans must not silently substitute for integer ticks or epochs.
    return all(type(row[k]) is type(v) and row[k] == v for k, v in expected.items())


def _replay(db, case, trace, size):
    names, jobs, action = case["names"], case["jobs"], case["action"]
    focus, change = case["focus_deadline"], case["change"]
    check(trace["case"] == case["case"] and trace["change"] == change, "wrong case")
    events = _history(db, names, change)
    outcomes = simulate(names, jobs, focus, action, change)
    recipes = [(names[0], 1, 4), (names[1], 1, 8), (names[2], 1, focus), *jobs]

    def consume(kind, **binding):
        check(events, f"missing {kind}")
        seq, actual, data, withdrawn = events.popleft()
        check(withdrawn == (revoked() is not None), "withdrawal order mismatch")
        check(kind == actual and all(data[k] == v for k, v in binding.items()), f"wrong {kind}")
        return seq

    tick = 0
    epochs, residents = [0, 0], [set(), set()]

    def revoked():
        return change[0] if change and tick >= change[1] else None

    for recipe, outcome, report in zip(recipes, outcomes, trace["reports"], strict=True):
        source, work, deadline = recipe
        task, disposition, ack, credited, repair = outcome
        slot = int(action[-1]) if task == "focus" else names.index(source)
        expected = dict(task=task, source=source, work=work, deadline=deadline, slot=slot,
                        disposition=disposition, ack=ack, credited=credited)
        check(_matches(report, expected), f"wrong report {task}")
        attempts = report["attempts"]
        check(len(attempts) == (0 if disposition == "withdrawn" else 1 + repair), "wrong attempts")
        worker, origins = f"slot-{slot}", residents[slot]
        for attempt_index, attempt in enumerate(attempts):
            fresh = action.startswith("clean") if task == "focus" else source not in origins
            if fresh or attempt_index or revoked() in origins:
                if epochs[slot]:
                    consume("retire", worker_id=worker, epoch=epochs[slot])
                origins.clear()
                tick += 1
                epochs[slot] += 1
                consume("start", worker_id=worker, epoch=epochs[slot])
            binding = dict(worker_id=worker, epoch=epochs[slot], job_id=source)
            artifact = f"{task}-{attempt_index}"
            read_tick, reason, sequence = tick, "job_revoked", None
            if source != revoked():
                consume("read", **binding, checked_at=tick)
                tick += work + (2 if source not in origins else 0)
                origins.add(source)
                consume("capture", **binding, artifact_id=artifact, captured_at=tick)
                payload, = db.execute("SELECT payload FROM escrow_artifacts WHERE artifact_id=?",
                                      (artifact,)).fetchone()
                target = dict(task_id=task, source=source, value=_value(source, work, size))
                check(payload == json.dumps(target, sort_keys=True).encode(), "wrong report bytes")
                captured = {s for s, in db.execute(
                    "SELECT source_job_id FROM escrow_sources WHERE artifact_id=?", (artifact,))}
                check(captured == origins, "wrong captured origins")
                reason = "source_revoked"
                if revoked() not in origins:
                    reason = "committed"
                    sequence = consume("commit", effect_id=task, artifact_id=artifact, checked_at=tick)
                    check(ack == tick, "wrong original acknowledgment")
            expected = dict(artifact=artifact, epoch=epochs[slot], read_tick=read_tick,
                            end_tick=tick, reason=reason, origins=sorted(origins), sequence=sequence)
            check(_matches(attempt, expected), f"wrong attempt {artifact}")
        if task == "focus":
            tick += 2
    check(not events and tick == trace["end_tick"], "extra mutations or wrong terminal tick")
    return outcomes


def verify_case(path, case, state_kib=4096):
    try:
        trace = json.loads((path / "trace.json").read_bytes())
        uri = (path / "ledger.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            return _counts(_replay(db, case, trace, state_kib))
    except (sqlite3.Error, OSError, ValueError, TypeError, IndexError, KeyError) as error:
        raise AuditError(f"{case['case']}: {error}") from error


def _counts(outcomes):
    timing = Counter()
    totals = Counter(cases=1)
    for _, disposition, ack, credited, repair in outcomes:
        stored = ack is not None
        timing[("on_time" if credited else "late") if stored else disposition] += 1
        totals.update(offered=1, stored=stored, credited=credited, repairs=repair,
                      repair_stored=repair and stored, repair_credited=repair and credited)
    return dict(totals, timing=dict(timing))


def _sum(rows):
    counts, timing = Counter(), Counter()
    for row in rows:
        counts.update({k: v for k, v in row.items() if k != "timing"})
        timing.update(row["timing"])
    return dict(counts, timing=dict(timing))


def verify(directory):
    directory = Path(directory)
    cases = registry()
    try:
        manifest = json.loads((directory / "manifest.json").read_bytes())
        size = manifest["state_kib"]
        check(type(size) is int and size in (1, 4096) and manifest["cases"] == cases, "wrong registry")
        check({p.name for p in directory.glob("case-*")} == {c["case"] for c in cases},
              "missing or extra case")
        if size == 4096:
            samples = json.loads((directory / "resources.json").read_bytes())
            usage = summarize(samples["before"], samples["after"])
            check(usage == samples["summary"] and usage["cpu_delta_usec"] > 0, "invalid counters")
            check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64},
                  "wrong limits")
            check(not any(samples["after"]["memory.events"].get(k, 0)
                          for k in ("oom", "oom_kill", "oom_group_kill")), "out of memory")
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise AuditError(f"invalid placement batch: {error}") from error
    groups = {}
    for case in cases:
        row = verify_case(directory / case["case"], case, size)
        groups.setdefault(case["family"], []).append(row)
    families = {family: _sum(rows) for family, rows in groups.items()}
    return dict(_sum(families.values()), status="ok", state_kib=size, families=families)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(verify(parser.parse_args().directory), indent=2, sort_keys=True))
