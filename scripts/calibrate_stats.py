"""Descriptive elapsed times for the measured, matched calibration blocks."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

from cohortguard.deadline import check
from .drain_replay import _load


def distribution(samples):
    """Nearest-rank p90, with a conventional midpoint median for even counts."""
    values = sorted(samples)
    n = len(values)
    if not n:
        return dict(count=0, min=None, median=None, p90=None, max=None)
    return dict(count=n, min=values[0], median=median(values),
                p90=values[(9 * n - 1) // 10], max=values[-1])


def _grouped(samples, levels):
    groups = {str(k): distribution(samples.get(k, ())) for k in levels}
    missing = [k for k in levels if not groups[str(k)]["count"]]
    medians = [v["median"] for v in groups.values()]
    ordered = None if missing else all(a < b for a, b in zip(medians, medians[1:]))
    return dict(groups=groups, missing=missing, strictly_increasing=ordered)


def _intervals(timing, actions, jobs, samples, commits, rebuilds):
    """Regeneration includes the input read and excludes nested publication."""
    published = [(a, b) for op, _, a, b in timing["spans"] if op == "publish"]
    by_id = {f"q{i}-{retry}": (i, retry, reason) for i, retry, _, _, reason in actions}
    choices, planner = [], 0
    for op, key, start, end in timing["spans"]:
        elapsed = end - start
        if op == "store":
            i, retry, reason = by_id[key]
            op = "commit" if reason == "committed" else "refusal"
            if op == "commit" and not retry:
                commits[jobs[i][2]].append(elapsed)
        elif op == "regenerate":
            elapsed -= sum(b - a for a, b in published if start <= a and b <= end)
            check(elapsed >= 0, "negative net regeneration time")
            rebuilds[jobs[by_id[key][0]][1]].append(elapsed)
        elif op == "choose":
            choices.append(elapsed)
            planner += elapsed
        elif op == "init":
            planner += elapsed
        samples[op].append(elapsed)
    samples["prepare"].append(timing["prepare_ns"])
    samples["elapsed"].append(timing["elapsed_ns"])
    return choices, planner


def _ticks(choices, commits, rebuilds):
    # Weight each eligible operation once, not each distinct cost class.
    unit = median(t / k for k, times in commits.items() for t in times)
    check(unit > 0, "zero reference duration")
    other = dict(choose=median(4 * t for t in choices),
                 regenerate=median(t / (3 + k) for k, times in rebuilds.items() for t in times))
    return dict(estimates_ns=dict(original_commit=unit, **other),
                within_factor_two={k: unit / 2 <= t <= 2 * unit for k, t in other.items()})


def _pairs(blocks, rules):
    result = {}
    for rule in sorted(set(rules) - {"margin"}):
        deltas = [times["margin"] - times[rule] for times in blocks.values()]
        result[rule] = dict(delta_ns=distribution(deltas), faster=sum(d < 0 for d in deltas),
                            tie=deltas.count(0), slower=sum(d > 0 for d in deltas))
    return result


def _variation(blocks, rules):
    groups, deviations = {}, []
    for family in sorted({f for f, _ in blocks}):
        groups[family] = {}
        for rule in rules:
            values = [times[rule] for (f, _), times in blocks.items() if f == family]
            check(len(values) == 5 and min(values) > 0, "incomplete or invalid repeat group")
            middle = median(values)
            groups[family][rule] = dict(elapsed_ns=distribution(values),
                                        spread=(max(values) - min(values)) / middle)
            deviations.extend(abs(t - middle) / middle for t in values)
    return dict(groups=groups, absolute_relative_deviation=distribution(deviations))


def summarize(directory, size=4096):
    """Validate the full batch, including warmups, before excluding warmup times."""
    from .calibrate_inputs import registry
    from .calibrate_replay import verify

    directory = Path(directory)
    verify(directory, size)
    samples, commits, rebuilds = defaultdict(list), defaultdict(list), defaultdict(list)
    counts = defaultdict(Counter)
    choices, planners, durations = defaultdict(list), defaultdict(list), defaultdict(list)
    orders, blocks = {}, defaultdict(dict)
    for spec in registry():
        if spec["warmup"]:
            continue
        folder = directory / spec["case"]
        timing, trace = _load(folder / "timing.json"), _load(folder / "trace.json")
        family, rule, jobs = spec["family"], spec["rule"], spec["jobs"]
        actions = trace["actions"]
        check(orders.setdefault((family, rule), actions) == actions, "different logical repeat")
        block = blocks[family, spec["repeat"]]
        check(rule not in block, "duplicate policy in repeat")
        block[rule] = timing["elapsed_ns"]
        decisions, planner = _intervals(timing, actions, jobs, samples, commits, rebuilds)
        choices[rule].extend(decisions)
        planners[rule].append(planner)
        durations[rule].append(timing["elapsed_ns"])
        counts[rule].update(cases=1, retries=sum(a[1] for a in actions),
                            denied=sum(a[4] != "committed" for a in actions),
                            stored=sum(t is not None for t in trace["ack"]),
                            logical_timely=sum(t is not None and t <= 4 * jobs[i][3]
                                               for i, t in enumerate(trace["ack"])))
    check(all(block.keys() == counts.keys() for block in blocks.values()), "unpaired policy")
    policies = {r: dict(counts[r], elapsed_ns=distribution(durations[r]),
                        choose_ns=distribution(choices[r]), planner_ns=distribution(planners[r]))
                for r in counts}
    store = _grouped(commits, range(1, 5))
    regen = _grouped(rebuilds, range(1, 4))
    tick = _ticks(samples["choose"], commits, rebuilds)
    tick["eligible_for_further_testing"] = (all(tick["within_factor_two"].values())
                                            and store["strictly_increasing"] is True
                                            and regen["strictly_increasing"] is True)
    return dict(operations_ns={op: distribution(values) for op, values in samples.items()},
                original_commit_ns_by_cost=store, regenerate_ns_by_passes=regen,
                tick=tick, policies=policies,
                margin_minus_control=_pairs(blocks, counts), repeat_noise=_variation(blocks, counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(summarize(parser.parse_args().directory), indent=2, sort_keys=True))
