"""Reconcile eviction traces with independent outcomes and read-only SQLite history."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from cohortguard.deadline import check
from cohortguard.resources import summarize
from cohortguard.temporal_audit import AuditError
from .eviction_fixture import registry
from .eviction_oracle import simulate
from .placement_replay import _counts, _history, _sum, _value


def _same(actual, expected):
    # Also distinguish booleans from integers inside nested reports and scans.
    return json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True)


def _capture(db, artifact, task, source, work, size, origins):
    payload, = db.execute("SELECT payload FROM escrow_artifacts WHERE artifact_id=?",
                          (artifact,)).fetchone()
    target = dict(task_id=task, source=source, value=_value(source, work, size))
    check(payload == json.dumps(target, sort_keys=True).encode(), "wrong report bytes")
    captured = {s for s, in db.execute(
        "SELECT source_job_id FROM escrow_sources WHERE artifact_id=?", (artifact,))}
    check(captured == origins, "wrong captured origins")


def _replay(db, case, trace, size):
    names, old, jobs = case["names"], case["old"], case["jobs"]
    focus, action, change = case["focus_deadline"], case["action"], case["change"]
    # _history runs audit_snapshot and checks the grants and withdrawal.
    events = _history(db, names, change)
    outcomes = simulate(names, old, jobs, focus, action, change)
    recipes = [(names[0], 1, 4), (names[1], 1, 12), (names[2], 1, focus), *jobs]
    epochs, caches, exposures = [0, 0], [set(), set()], [set(), set()]
    tick = 0

    def revoked():
        return change[0] if change and tick >= change[1] else None

    def consume(kind, **binding):
        check(events, f"missing {kind}")
        seq, actual, data, withdrawn = events.popleft()
        check(withdrawn == (revoked() is not None), "withdrawal order mismatch")
        check(kind == actual and all(data[k] == v for k, v in binding.items()), f"wrong {kind}")
        return seq

    def read(slot, source, work):
        nonlocal tick
        consume("read", worker_id=f"slot-{slot}", epoch=epochs[slot], job_id=source, checked_at=tick)
        exposures[slot].add(source)
        if source not in caches[slot]:
            caches[slot].add(source)
            tick += 2
        tick += work

    check(len(trace["evictions"]) == 2, "expected two evictions")
    for recipe, outcome, report in zip(recipes, outcomes, trace["reports"], strict=True):
        source, work, deadline = recipe
        task, disposition, ack, credited, repair = outcome
        slot = int(action[-1]) if task == "focus" else names.index(source)
        cache, origins, worker = caches[slot], exposures[slot], f"slot-{slot}"
        attempts = []
        for index in range(0 if disposition == "withdrawn" else 1 + repair):
            fresh = action.startswith("clean") if task == "focus" else source not in cache
            if fresh or index or revoked() in origins:
                if epochs[slot]:
                    consume("retire", worker_id=worker, epoch=epochs[slot])
                origins.clear()
                cache.clear()
                tick += 1
                epochs[slot] += 1
                consume("start", worker_id=worker, epoch=epochs[slot])
            artifact = f"{task}-{index}"
            read_tick, reason, sequence = tick, "job_revoked", None
            if source != revoked():
                read(slot, source, work)
                consume("capture", worker_id=worker, epoch=epochs[slot], job_id=source,
                        artifact_id=artifact, captured_at=tick)
                _capture(db, artifact, task, source, work, size, origins)
                reason = "source_revoked"
                if revoked() not in origins:
                    reason = "committed"
                    sequence = consume("commit", effect_id=task, artifact_id=artifact, checked_at=tick)
                    check(ack == tick, "wrong original acknowledgment")
            attempts.append(dict(artifact=artifact, epoch=epochs[slot], read_tick=read_tick,
                                 end_tick=tick, reason=reason, origins=sorted(origins), sequence=sequence))
        expected = dict(task=task, source=source, work=work, deadline=deadline, slot=slot,
                        disposition=disposition, ack=ack, credited=credited, attempts=attempts)
        check(_same(report, expected), f"wrong report {task}")
        if task in ("warm0", "warm1"):
            # Both private reads must be present, even the repeated one.
            # Discarding a cache entry cannot erase its epoch's read history.
            evicted = old[slot]
            repeat = evicted if evicted == names[3] else source
            read(slot, evicted, 1)
            read(slot, repeat, 1)
            cache.remove(evicted)
            entry = dict(slot=slot, old=evicted, repeat=repeat, epoch=epochs[slot], tick=tick,
                         cache=sorted(cache), origins=sorted(origins), released=True,
                         old_value=_value(evicted, 1, size), repeat_value=_value(repeat, 1, size))
            check(_same(trace["evictions"][slot], entry), f"wrong eviction {slot}")
        elif task == "focus":
            tick += 2
    check(not events, "extra mutations")
    check(trace["case"] == case["case"] and _same(trace["change"], change)
          and _same(trace["end_tick"], tick), "wrong case, withdrawal or terminal tick")
    return outcomes


def verify_case(path, case, state_kib=4096):
    path = Path(path)
    try:
        check(type(state_kib) is int and state_kib in (1, 4096), "wrong fixture size")
        trace = json.loads((path / "trace.json").read_bytes())
        uri = (path / "ledger.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            return _counts(_replay(db, case, trace, state_kib))
    except (sqlite3.Error, OSError, ValueError, TypeError, IndexError, KeyError) as error:
        raise AuditError(f"{case['case']}: {error}") from error


def verify(directory):
    directory = Path(directory)
    cases = registry()
    try:
        manifest = json.loads((directory / "manifest.json").read_bytes())
        size = manifest["state_kib"]
        check(type(size) is int and size in (1, 4096) and _same(manifest["cases"], cases), "wrong registry")
        check({p.name for p in directory.glob("case-*")} == {c["case"] for c in cases},
              "missing or extra case")
        if size == 4096:
            samples = json.loads((directory / "resources.json").read_bytes())
            usage = summarize(samples["before"], samples["after"])
            check(_same(usage, samples["summary"]) and usage["cpu_delta_usec"] > 0, "invalid counters")
            check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64},
                  "wrong limits")
            check(not any(samples["after"]["memory.events"].get(k, 0)
                          for k in ("oom", "oom_kill", "oom_group_kill")), "out of memory")
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise AuditError(f"invalid eviction batch: {error}") from error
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
