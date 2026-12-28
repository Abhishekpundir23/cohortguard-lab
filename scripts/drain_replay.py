"""Check timed report service against the caller trace and a read-only ledger.

Denials leave no ledger event. A revoke has a sequence but no timestamp.
Check the caller's logical schedule against every recorded mutation, including
the order of withdrawals relative to reads, captures and successful commits.
"""

import argparse
from collections import Counter, defaultdict, deque
from contextlib import closing
from itertools import islice
import json
from pathlib import Path
import sqlite3

from cohortguard.deadline import check
from cohortguard.resources import summarize
from cohortguard.temporal_audit import AuditError, audit_snapshot
from .drain_inputs import EVENTS, RULES, SOURCES, TARGETS, bursts
from .drain_oracle import simulate
from .eviction_replay import _capture, _same


def _load(path):
    def unique(pairs):
        fields = dict(pairs)
        check(len(fields) == len(pairs), "duplicate field")
        return fields

    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def _protected(jobs, changes):
    """Fixed before service, independent of the actual dispatch order."""
    clock, result = 0, set()
    for i in sorted(range(len(jobs)), key=lambda k: (jobs[k][3], k)):
        aux, _, cost, due = jobs[i]
        clock += cost
        if clock <= due and not any(s in (TARGETS[i], aux) and t <= due for s, t in changes):
            result.add(i)
    return result


def _reconcile(db, spec, trace, size):
    # Independently replay provenance, authority, quotas and all effect bytes.
    check(audit_snapshot(db)["status"] == "ok", "disputed history")
    jobs = spec["jobs"]
    expected = simulate(jobs, spec["changes"], spec["rule"])
    check(_same(trace, expected), "trace differs from independent schedule")
    events = deque((kind, json.loads(data)) for kind, data in db.execute(
        "SELECT kind,data FROM authority_events ORDER BY sequence"))
    changes = deque(sorted(spec["changes"], key=lambda pair: pair[1]))
    revoked = set()

    def take(kind, **fields):
        check(events, f"missing {kind}")
        actual, data = events.popleft()
        check(kind == actual and all(data[k] == v for k, v in fields.items()), f"wrong {kind}")

    def advance(tick):
        while changes and changes[0][1] <= tick:
            source, _ = changes.popleft()
            take("revoke", job_id=source)
            revoked.add(source)

    def capture(i, retry, start):
        aux, passes, _, _ = jobs[i]
        target, task = TARGETS[i], f"q{i}"
        worker = dict(worker_id=f"slot-{i}", epoch=1 + retry)
        artifact = f"{task}-{retry}"
        take("start", **worker)
        reads = [target] if retry or aux is None else [aux, target]
        for source in reads:
            take("read", **worker, job_id=source, checked_at=start)
        tick = start + (3 + passes if retry else 0)
        if retry:
            advance(tick)
        take("capture", **worker, job_id=target, artifact_id=artifact, captured_at=tick)
        _capture(db, artifact, task, target, passes, size, set(reads))
        take("retire", **worker)

    for source in SOURCES:
        take("register", job_id=source, tenant="tenant", destination="report-store",
             byte_budget=100000, max_releases=10, expires_at=None)
    for i in range(len(TARGETS)):
        capture(i, 0, 0)

    ack = [None] * len(jobs)
    retries = denied = timely_retries = 0
    for i, retry, start, end, reason in expected["actions"]:
        advance(start)
        check(TARGETS[i] not in revoked, "dispatched a withdrawn target")
        if retry:
            retries += 1
            capture(i, retry, start)
        advance(end)
        aux, _, _, due = jobs[i]
        if TARGETS[i] in revoked or (not retry and aux in revoked):
            check(reason == "source_revoked", "expected refusal")
            denied += 1
        else:
            check(reason == "committed" and ack[i] is None, "unexpected release")
            take("commit", effect_id=f"q{i}", artifact_id=f"q{i}-{retry}",
                 destination="report-store", checked_at=end)
            ack[i] = end
            timely_retries += retry * (end <= due)
    # A permission change after service still belongs in the ledger.
    if changes:
        advance(changes[-1][1])
    check(not events and ack == expected["ack"], "extra mutations or missing acknowledgment")
    check(all(t is not None or TARGETS[i] in revoked for i, t in enumerate(ack)), "unfinished report")
    stored = sum(t is not None for t in ack)
    timely = {i for i, t in enumerate(ack) if t is not None and t <= jobs[i][3]}
    protected = _protected(jobs, spec["changes"])
    check(spec["rule"] != "anchor" or protected <= timely, "anchor lost a protected report")
    return dict(cases=1, offered=len(ack), stored=stored, timely=len(timely), late=stored - len(timely),
                protected=len(protected), protected_timely=len(protected & timely),
                missed_protected=len(protected - timely),
                withdrawn=len(ack) - stored, retries=retries, timely_retries=timely_retries, denied=denied)


def verify_case(path, spec, size=4096):
    path = Path(path)
    try:
        check(type(size) is int and size in (1, 4096), "wrong input size")
        uri = (path / "ledger.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            return _reconcile(db, spec, _load(path / "trace.json"), size)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        raise AuditError(f"{spec['case']}: {exc}") from exc


def _matrix(cases):
    grid = list(islice(bursts(), 1024))
    allowed = {json.dumps(schedule) for schedule in EVENTS}
    counts, indices = defaultdict(Counter), {}
    for spec in cases:
        family, index = spec["family"], spec["index"]
        check(type(index) is int and 0 <= index < len(grid) and _same(grid[index], spec["jobs"]),
              "diagnostic jobs differ from frozen burst")
        check(indices.setdefault(family, index) == index, "unmatched diagnostic jobs")
        schedule = json.dumps(spec["changes"])
        check(schedule in allowed, "unexpected permission schedule")
        counts[family][schedule, spec["rule"]] += 1
    check(len(counts) == len(set(indices.values())) == 4, "incomplete or repeated diagnostic families")
    for row in counts.values():
        branches = {change for change, _ in row}
        check(len(branches) == 2 and "[]" in branches, "missing permission comparison")
        check(row == Counter((b, rule) for b in branches for rule in RULES),
              "missing or duplicate rule for a diagnostic")


def verify(directory, size=4096):
    from .drain_fixture import registry

    directory = Path(directory)
    cases = registry()
    try:
        check(type(size) is int and size in (1, 4096), "wrong input size")
        manifest = _load(directory / "manifest.json")
        check(_same(manifest, dict(cases=cases, state_kib=size)), "invalid manifest")
        _matrix(cases)
        names = {spec["case"] for spec in cases}
        check(len(names) == len(cases) and names == {p.name for p in directory.glob("case-*")},
              "missing, duplicate or extra case")
        if size == 4096:
            samples = _load(directory / "resources.json")
            usage = summarize(samples["before"], samples["after"])
            check(_same(usage, samples["summary"]) and usage["cpu_delta_usec"] > 0, "invalid counters")
            check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64},
                  "wrong limits")
            check(not any(samples["after"]["memory.events"].get(k, 0)
                          for k in ("oom", "oom_kill", "oom_group_kill")), "out of memory")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise AuditError(f"invalid batch: {exc}") from exc
    totals, families, rules = Counter(), defaultdict(Counter), defaultdict(Counter)
    for spec in cases:
        row = verify_case(directory / spec["case"], spec, size)
        totals.update(row)
        families[spec["family"]].update(row)
        rules[spec["rule"]].update(row)
    return dict(totals, status="ok", state_kib=size, families=dict(families), rules=dict(rules))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(verify(parser.parse_args().directory), indent=2, sort_keys=True))
