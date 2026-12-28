"""Audit store-overrun traces against the quarter-tick ledger and fixed promises.

A denial leaves no ledger entry. Withdrawals have an order but no timestamp.
Check the scripted timing against every recorded read, capture and commit.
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
from .drain_inputs import EVENTS, SOURCES, TARGETS, bursts
from .drain_replay import _load, _protected
from .eviction_replay import _capture, _same


def _reconcile(db, spec, trace, size):
    from .margin_oracle import simulate

    check(audit_snapshot(db)["status"] == "ok", "disputed history")
    jobs, profile = spec["jobs"], spec["profile"]
    expected = simulate(jobs, spec["changes"], profile, spec["rule"])
    check(_same(trace, expected), "trace differs from independent schedule")
    events = deque((kind, json.loads(data)) for kind, data in db.execute(
        "SELECT kind,data FROM authority_events ORDER BY sequence"))
    changes = deque((source, 4 * t) for source, t in spec["changes"])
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
        tick = start
        if retry:
            # An overrun delays capture but never changes the report's bytes.
            tick += 4 * (3 + passes + (profile == f"r{i}"))
            advance(tick)
        take("capture", **worker, job_id=target, artifact_id=artifact, captured_at=tick)
        _capture(db, artifact, task, target, passes, size, set(reads))
        take("retire", **worker)
        return tick

    for source in SOURCES:
        take("register", job_id=source, tenant="tenant", destination="report-store",
             byte_budget=100000, max_releases=10, expires_at=None)
    for i in range(len(TARGETS)):
        capture(i, 0, 0)

    pending = dict.fromkeys(range(len(jobs)), 0)
    ack = [None] * len(jobs)
    previous = retries = denied = timely_retries = 0
    fee = int(profile != "exact")
    for i, retry, start, end, reason in trace["actions"]:
        check(start == previous + fee, "wrong dispatch charge")
        advance(start)
        check(TARGETS[i] not in revoked and pending.pop(i, None) == retry, "invalid dispatch")
        aux, _, cost, due = jobs[i]
        ready = capture(i, retry, start) if retry else start
        retries += retry
        check(end == ready + 4 * (cost + (not retry and profile == f"s{i}")), "wrong service duration")
        previous = end
        advance(end)
        if TARGETS[i] in revoked or (not retry and aux in revoked):
            check(reason == "source_revoked", "expected refusal")
            denied += 1
            if TARGETS[i] not in revoked:
                pending[i] = 1
        else:
            check(reason == "committed", "unexpected release result")
            take("commit", effect_id=f"q{i}", artifact_id=f"q{i}-{retry}",
                 destination="report-store", checked_at=end)
            ack[i] = end
            timely_retries += retry * (end <= 4 * due)

    advance(previous + fee)
    check(all(TARGETS[i] in revoked for i in pending), "unfinished active report")
    if changes:
        advance(changes[-1][1])
    check(not events and ack == trace["ack"], "extra mutations or missing acknowledgment")
    stored = sum(t is not None for t in ack)
    timely = {i for i, t in enumerate(ack) if t is not None and t <= 4 * jobs[i][3]}
    protected = _protected(jobs, spec["changes"])
    return dict(cases=1, offered=len(ack), stored=stored, timely=len(timely), late=stored - len(timely),
                protected=len(protected), protected_timely=len(protected & timely),
                missed_protected=len(protected - timely), withdrawn=len(ack) - stored,
                retries=retries, timely_retries=timely_retries, denied=denied)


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
    from .margin_inputs import RULES

    grid = list(islice(bursts(), 1024))
    allowed = {json.dumps(schedule) for schedule in EVENTS if schedule}
    stress = {"plan"} | {f"{kind}{i}" for kind in "sr" for i in range(len(TARGETS))}
    counts, pairs = defaultdict(Counter), {}
    for spec in cases:
        family, index = spec["family"], spec["index"]
        check(type(index) is int and 0 <= index < len(grid) and _same(grid[index], spec["jobs"]),
              "diagnostic jobs differ from frozen burst")
        key = index, json.dumps(spec["changes"])
        check(key[1] in allowed and pairs.setdefault(family, key) == key, "unmatched burst or withdrawal")
        counts[family][spec["profile"], spec["rule"]] += 1
    check(len(counts) == len({i for i, _ in pairs.values()}) == 4, "incomplete or repeated families")
    for row in counts.values():
        profiles = {profile for profile, _ in row}
        check("exact" in profiles and len(profiles) == 2 and profiles <= stress | {"exact"},
              "missing or invalid stress profile")
        check(row == Counter((p, rule) for p in profiles for rule in RULES),
              "missing or duplicate rule for a diagnostic")


def verify(directory, size=4096):
    from .margin_fixture import registry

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
    totals = Counter()
    groups = {name: defaultdict(Counter) for name in ("family", "rule", "profile")}
    for spec in cases:
        row = verify_case(directory / spec["case"], spec, size)
        totals.update(row)
        for key, group in groups.items():
            group[spec[key]].update(row)
    return dict(totals, status="ok", state_kib=size, families=dict(groups["family"]),
                rules=dict(groups["rule"]), profiles=dict(groups["profile"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(verify(parser.parse_args().directory), indent=2, sort_keys=True))
