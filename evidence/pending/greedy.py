"""Exploratory comparison using the same preservation test, without subset search.

Run as a module from the repository root after producing model.jsonl.
This changes neither the preregistered metrics nor the measured trial.
"""

from collections import Counter
import json
from pathlib import Path

from scripts.pending_policy import DISPATCH, MS, _preserves, cost, route_for, suffix
from scripts.pending_screen import model


def greedy(jobs, notice, eligible):
    scenarios = [list(suffix(jobs, notice, resolved)) for resolved in (False, True)]
    start, order = DISPATCH, []
    for i in eligible:
        end = start + cost(jobs, i, route_for(jobs, i))
        if _preserves(jobs, scenarios, set(order) | {i}, start, end):
            order.append(i)
            start = end
    return order


def compare():
    stats, different = Counter(), []
    for line in (Path(__file__).parent / "model.jsonl").read_text().splitlines():
        row = json.loads(line)
        plans, hits, jobs = row["plans"], row["hits"], row["jobs"]
        eligible = plans["eager"]
        if eligible != plans["slack"]:
            raise ValueError("unexpected threshold decision")
        order = greedy(jobs, row["notice"], eligible)
        if not row["withdrawn"]:
            stats.update(plans=1, distinct=int(plans["guard"] != order))
            if order != plans["guard"]:
                different.append(dict(index=row["index"], notice=row["notice"],
                                      guard=plans["guard"], greedy=order))
        for j, ms in enumerate(range(0, 221, 2)):
            got = model(jobs, row["notice"], "eager", order, row["withdrawn"], ms * MS)
            wait, guard = hits["wait"][j], hits["guard"][j]
            stats.update(cases=1, timely=got.bit_count(),
                         gain_vs_wait=(got & ~wait).bit_count(), loss_vs_wait=(wait & ~got).bit_count(),
                         gain_vs_guard=(got & ~guard).bit_count(),
                         loss_vs_guard=(guard & ~got).bit_count())
    return dict(stats=stats, different=different)


if __name__ == "__main__":
    print(json.dumps(compare(), sort_keys=True, indent=2))
