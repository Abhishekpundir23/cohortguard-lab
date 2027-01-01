"""Verify all calibration evidence and every timed route before scoring."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from math import ceil
from pathlib import Path

from cohortguard.deadline import check
from cohortguard.resources import summarize
from .drain_inputs import compact
from .drain_replay import _load
from .eviction_replay import _same
from .priced_inputs import CALIBRATION, PROBE_BUDGET, RULES, WITNESSES, registry
from .priced_oracle import choices, evaluate
from .priced_trace import verify_trace
from .route_oracle import evaluate as pilot_order

PILOT_ID = "cc681c875e7e26943b7a95c6b49cfeaf792e9bc1f264e2fd68727a7781fde910"
MAIN_ID = "d8fd30ea736addd8c501eab24dd31ab9a0274d5abfc81bdf7f00a3694919034b"
BASE = ("VVVVVV", -1)


def percentile(samples, percentage):
    return sorted(samples)[(len(samples) * percentage + 99) // 100 - 1]


@lru_cache(maxsize=10)
def plans(jobs, profiles, budget):
    return choices(jobs, json.loads(profiles), budget)


def verify_case(directory, spec, config=None, small=False):
    trace = _load(directory / "trace.json")
    jobs, rule = spec["jobs"], spec["rule"]
    duration = trace["dispatch"] - trace["request"]
    end = trace["decision_end"]
    check(type(end) is int and trace["request"] <= end <= trace["events"][1][-1], "decision clock")
    over = False
    if config is None:
        proposal = plan = {"views": BASE, "split": ("DVDVDV", -1)}[rule]
        order = pilot_order(jobs, plan, spec["changes"], elapsed=duration)[0]
    else:
        profiles, budget = config["profiles"], config["budget"]
        if rule == "fixed":
            proposal = (WITNESSES[spec["index"]], -1)
        else:
            proposal = plans(tuple(map(tuple, jobs)), compact(profiles), budget)[rule]
        over = rule == "guard" and end - trace["request"] > budget
        plan = BASE if over else proposal
        order = evaluate(jobs, plan, spec["changes"], profiles[1], elapsed=duration)[0]
    check(_same(trace["proposed"], proposal), "wrong proposal")
    row = verify_trace(directory, spec, plan, order, small)
    row.update(over=over, proposal=proposal, selection_ns=end - trace["request"])
    return row


def verify(directory, config=None):
    pilot = config is None
    cases = registry(pilot)
    check(sha256("".join(map(compact, cases)).encode()).hexdigest() ==
          (PILOT_ID if pilot else MAIN_ID), "registry changed")
    check(_same(config, _load(directory / "prices.json")), "wrong prices")
    check({p.name for p in directory.iterdir()} ==
          {"before.json", "after.json", "ingestion.json", "prices.json",
           *(s["case"] for s in cases)}, "wrong batch contents")
    inputs = _load(directory / "ingestion.json")
    examples = {str(s["index"]): s for s in cases}
    check(inputs.keys() == examples.keys(), "missing pool")
    intake_ns, largest = 0, 0
    for key, group in inputs.items():
        check(len(group) == 6, "missing source")
        total = 0
        for i, row in enumerate(group):
            n = examples[key]["jobs"][i][1] * 1048576
            expected = [n, n // 256 * (31806 + 5 * i)]
            check(row["target"] == "ABCDEF"[i] and row["bytes"] == n and
                  row["partitions"] == n // 65536 and _same(row["answers"], [expected] * 2),
                  "ingestion mismatch")
            total += n
            for stage in ("load_ns", "certify_ns", "compare_ns"):
                check(type(row[stage]) is int and row[stage] > 0, "missing setup timing")
                intake_ns += row[stage]
        largest = max(largest, total)
    usage = summarize(_load(directory / "before.json"), _load(directory / "after.json"))
    check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64}
          and usage["cpu_delta_usec"] > 0 and not any(usage["memory_events_delta"].values())
          and usage["memory_peak_bytes"] >= largest, "unexpected resource usage")
    rows = [verify_case(directory / s["case"], s, config) for s in cases]
    counts, costs = Counter(), Counter()
    for row in rows:
        counts.update(row["counts"])
        costs.update(row["costs_ns"])
    return rows, dict(counts=counts, costs_ns=costs, resources=usage, intake_ns=intake_ns,
                      ledger_bytes=sum(r["disk"] for r in rows), largest_pool=largest)


def calibration(directory, probes=None):
    rows, info = verify(directory)
    samples = defaultdict(list)
    for r in rows:
        for item in r["builds"]:
            name = "V" if item["route"] == "V" else f'D{item["mib"]}'
            samples[name].append(item["build_ns"])
        for call in r["calls"]:
            samples["store" if call["reason"] == "committed" else "deny"].append(call["ns"])
        samples["publish"].extend(r["withdrawals"])
    check(set(samples) == {"store", "deny", "publish", "V", "D4", "D6", "D8"}, "missing price")
    profiles = [{k: percentile(v, q) for k, v in samples.items()} for q in (25, 50, 75)]
    info.update(profiles=profiles, sample_counts={k: len(v) for k, v in samples.items()})
    if probes is None:
        return info

    jobs = {s["index"]: s["jobs"] for s in registry(True)}
    expected = {i: choices(jobs[i], profiles, PROBE_BUDGET) for i in CALIBRATION}
    data, rules = iter(_load(probes)), RULES[:-1]
    timings = defaultdict(list)
    for turn in range(15):
        for index in CALIBRATION:
            offset = (turn + index) % len(rules)
            for rule in rules[offset:] + rules[:offset]:
                item = next(data, None)
                check(item and _same([item["turn"], item["index"], item["rule"], item["plan"]],
                                     [turn, index, rule, expected[index][rule]])
                      and type(item["ns"]) is int and item["ns"] > 0, "bad probe")
                timings[rule].append(item["ns"])
    check(list(data) == [], "extra probes")
    return dict(profiles=profiles, budget=ceil(percentile(timings["guard"], 90) * 5 / 4),
                selection={rule: percentile(times, 50) for rule, times in timings.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--probes", type=Path)
    parser.add_argument("--prices", type=Path)
    parser.add_argument("--rows", type=Path)
    args = parser.parse_args()
    if args.prices:
        from .priced_stats import aggregate

        records, result = verify(args.directory, _load(args.prices))
        result.update(aggregate(records))
        if args.rows:
            with args.rows.open("x") as f:
                for record in records:
                    f.write(compact(record))
    else:
        result = calibration(args.directory, args.probes)
    print(json.dumps(result, indent=2, sort_keys=True))
