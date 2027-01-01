"""Recompute plans independently and check the entire planning-delay interval."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from cohortguard.deadline import check
from .drain_inputs import compact
from .priced_oracle import choices, evaluate, points
from .priced_policy import SINGLE, VIEWS, choose, dispatch, path, price, work
from .route_inputs import PRIMARY, STRESS, development


def transitions(masks):
    previous = None
    result = []
    for t, value in masks:
        if previous != value:
            result.append((t, value))
        previous = value
    return result


def check_intervals(jobs, profiles, budget, selection):
    """Compare actual path crossings to an exhaustive subset oracle."""
    checked = Counter()
    for profile in profiles:
        for history in PRIMARY:
            baseline = evaluate(jobs, VIEWS, history, profile)[1]
            for plan in SINGLE:
                expected = points(jobs, plan, history, profile, budget)
                actual = list(path(jobs, plan, history, profile, budget))
                check(transitions(expected.items()) == transitions(actual), "missed timely transition")
                if plan == selection:
                    check(not any(baseline & ~mask for mask in expected.values()), "unsafe switch")
                checked["scenarios"] += 1
                checked["oracle_points"] += len(expected)
                checked["reachable_intervals"] += len(actual)
                checked["mask_changes"] += len(transitions(actual)) - 1
    return checked


def screen(config, output):
    profiles, budget, overhead = config["profiles"], config["budget"], config["selection"]
    checks, switches, totals, paid = Counter(), Counter(), defaultdict(lambda: defaultdict(Counter)), Counter()
    differences = defaultdict(list)
    median = profiles[1]
    for index, jobs in enumerate(development()):
        plans = choices(jobs, profiles, budget)
        for name, plan in plans.items():
            check(plan == choose(jobs, name, profiles, budget), "different search outcome")
            switches[name] += int(plan != VIEWS)
            if plan != plans["guard"]:
                differences[name].append(index)
        checks.update(check_intervals(jobs, profiles, budget, plans["guard"]))
        histories = []
        for history in PRIMARY + STRESS:
            group = "primary" if history in PRIMARY else "stress"
            results = {}
            for rule, plan in plans.items():
                start = price(jobs, plan, median) + len(history) * median["publish"] + overhead[rule]
                service = work(jobs, plan, history, median)
                order, mask, _ = dispatch(jobs, service, start)
                expected = evaluate(jobs, plan, history, median, elapsed=start)
                check((order, mask) == expected[:2], "wrong priced schedule")
                results[rule] = expected
            base = results["reactive"][1]
            for rule, (_, hits, allowed, prep, finish) in results.items():
                check(allowed == results["reactive"][2] and not hits & ~allowed, "authority mismatch")
                totals[group][rule].update(cases=1, authorized=allowed.bit_count(), timely=hits.bit_count(),
                                           gain=(hits & ~base).bit_count(), loss=(base & ~hits).bit_count(),
                                           prep_ns=prep, finish_ns=finish)
            if group == "primary":
                free = evaluate(jobs, VIEWS, history, median)[1]
                guard = results["guard"][1]
                status = "fallback" if plans["guard"] == VIEWS else "switch"
                paid[status + "_loss_vs_free"] += (free & ~guard).bit_count()
                paid[status + "_gain_vs_free"] += (guard & ~free).bit_count()
            histories.append(dict(changes=history, outcomes=results))
        output.write(compact(dict(index=index, jobs=jobs, plans=plans, histories=histories)))
    check(checks["scenarios"] == 128 * 3 * 5 * 6 and not paid["switch_loss_vs_free"],
          "incomplete interval coverage or lost protected report")
    return dict(checks=checks, switches=switches, different_from_guard=differences,
                primary_guard=paid, totals=totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prices", type=Path)
    parser.add_argument("--rows", type=Path, required=True)
    args = parser.parse_args()
    with args.rows.open("x") as stream:
        print(json.dumps(screen(json.loads(args.prices.read_text()), stream), indent=2, sort_keys=True))
