"""Bind monotonic pilot observations to independently replayed store histories.

The ledger orders successful mutations. Elapsed intervals, including denials,
are observer records. Consistency checks cannot authenticate the observer's clock.
"""

import argparse
from collections import Counter, defaultdict, deque
from itertools import islice
import json
from pathlib import Path

from cohortguard.deadline import check
from cohortguard.resources import summarize
from cohortguard.temporal_audit import AuditError
from .drain_inputs import EVENTS, bursts
from .drain_replay import _load
from .eviction_replay import _same
from .margin_oracle import simulate
from .margin_replay import verify_case as verify_ledger


def _resources(directory):
    raw = _load(directory / "resources.json")
    usage = summarize(raw["before"], raw["after"])
    check(_same(usage, raw["summary"]) and usage["cpu_delta_usec"] > 0, "invalid cgroup counters")
    check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64},
          "unexpected container limits")
    check(not any(raw["after"]["memory.events"].get(key, 0)
                  for key in ("oom", "oom_kill", "oom_group_kill")), "out of memory")


def _timing(data, spec, actions, size):
    check(isinstance(data, dict) and set(data) == {
        "prepare_ns", "elapsed_ns", "pool_bytes", "spans", "refusals"}, "wrong timing fields")
    for field in ("prepare_ns", "elapsed_ns", "pool_bytes"):
        check(type(data[field]) is int and data[field] >= 0, f"invalid {field}")
    check(data["pool_bytes"] == 8 * size * 1024, "wrong retained pool size")
    check(isinstance(data["spans"], list), "invalid span list")
    spans = {}
    for row in data["spans"]:
        check(isinstance(row, list) and len(row) == 4, "malformed span")
        kind, label, start, end = row
        check(isinstance(kind, str) and isinstance(label, str), "invalid span identifier")
        check(type(start) is type(end) is int and 0 <= start <= end <= data["elapsed_ns"],
              "invalid monotonic interval")
        check((kind, label) not in spans, "duplicate timing span")
        spans[kind, label] = start, end

    # Reconstruct a tree of expected calls from the independent logical schedule.
    # A child must finish before its next sibling and before its parent returns.
    changes = deque((source, 4 * tick) for source, tick in spec["changes"])

    def publications(through):
        while changes and changes[0][1] <= through:
            yield "publish", changes.popleft()[0], ()

    def sequence(calls, lower, upper):
        for kind, label, children in calls:
            check((kind, label) in spans, f"missing {kind} span for {label}")
            start, end = spans.pop((kind, label))
            check(lower <= start and end <= upper, f"misordered {kind} span for {label}")
            if children:
                sequence(children, start, end)
            lower = end

    calls = [("init", spec["rule"], ())]
    refusals = []
    for i, retry, start, end, reason in actions:
        artifact = f"q{i}-{retry}"
        calls.extend(publications(start))
        calls.append(("choose", artifact, ()))
        if retry:
            captured = start + 4 * (3 + spec["jobs"][i][1])
            children = [("read", artifact, ()), *publications(captured)]
            calls.append(("regenerate", artifact, children))
        calls.extend(publications(end))
        calls.append(("store", artifact, [("validate", artifact, ())]))
        if reason == "source_revoked":
            calls.append(("record", artifact, ()))
            refusals.append([artifact, end, reason])
    if changes:
        calls.extend(publications(changes[-1][1]))
    sequence(calls, 0, data["elapsed_ns"])
    check(not spans, "unexpected timing spans")
    check(_same(data["refusals"], refusals), "incorrect caller refusal log")


def verify_case(path, spec, size=4096):
    counts = verify_ledger(path, spec, size)
    try:
        check(spec["profile"] == "plan", "expected dispatch charge without hidden delays")
        expected = simulate(spec["jobs"], spec["changes"], "plan", spec["rule"])
        _timing(_load(Path(path) / "timing.json"), spec, expected["actions"], size)
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        raise AuditError(f"{spec['case']}: {exc}") from exc
    return counts


def _matrix(cases):
    grid = list(islice(bursts(), 1024))
    rules = {"margin", "priced", "first", "anchor", "moore"}
    positions = set(range(len(rules)))
    measured = defaultdict(list)
    warm = []
    for spec in cases:
        i, rep, pos = spec["index"], spec["repeat"], spec["position"]
        check(type(i) is int and 0 <= i < len(grid) and _same(spec["jobs"], grid[i]),
              "calibration includes unregistered or held-out work")
        check(spec["profile"] == "plan" and spec["rule"] in rules and
              any(_same(spec["changes"], history) for history in EVENTS), "wrong policy or history")
        check(type(spec["warmup"]) is bool and type(rep) is type(pos) is int and pos in positions,
              "invalid arm position or warmup flag")
        if spec["warmup"]:
            check(rep == -1, "invalid warmup repeat")
            warm.append(spec["rule"])
        else:
            check(rep in positions, "invalid measured repeat")
            key = spec["family"], i, json.dumps(spec["changes"])
            measured[key].append((rep, pos, spec["rule"]))
    check(len(warm) == len(rules) and set(warm) == rules and len(measured) == 4,
          "missing or repeated warmup or measured block")
    for entries in measured.values():
        for a, b in ((0, 1), (0, 2), (1, 2)):
            check(len(entries) == len(positions) ** 2 == len({(e[a], e[b]) for e in entries}),
                  "unbalanced policy, repeat or arm position")


def verify(directory, size=4096):
    from .calibrate_inputs import registry

    directory = Path(directory)
    cases = registry()
    try:
        check(type(size) is int and size in (1, 4096), "wrong input size")
        check(_same(_load(directory / "manifest.json"), dict(cases=cases, state_kib=size)),
              "manifest differs from calibration plan")
        _matrix(cases)
        expected = {spec["case"] for spec in cases}
        check(len(expected) == len(cases) and expected == {p.name for p in directory.glob("case-*")},
              "missing, duplicate or extra case")
        check(_same(_load(directory / "failures.json"), []), "incomplete calibration")
        settings = _load(directory / "settings.json")
        clock = settings["clock"]
        check(clock["monotonic"] is True and clock["adjustable"] is False and
              clock["resolution"] > 0, "invalid measurement clock")
        check(settings["pragmas"]["foreign_keys"] == 1 and settings["pragmas"]["journal_mode"] and
              settings["pragmas"]["synchronous"] > 0, "unexpected database settings")
        if size == 4096:
            _resources(directory)
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        raise AuditError(f"invalid calibration: {exc}") from exc

    warmup, measured = Counter(), Counter()
    for spec in cases:
        totals = warmup if spec["warmup"] else measured
        totals.update(verify_case(directory / spec["case"], spec, size))
    return dict(status="ok", state_kib=size, warmup=dict(warmup), measured=dict(measured))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(verify(parser.parse_args().directory), indent=2, sort_keys=True))
