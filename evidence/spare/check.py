"""Recount published masks without importing either policy or simulator."""

from collections import Counter
import gzip
from itertools import permutations
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
HISTORIES = ("", "X", "Y", "XY")
NAMES = "ABCDEF"


def require(test, what):
    if not test:
        raise ValueError(what)


def ids(mask):
    return {s for i, s in enumerate(NAMES) if mask & (1 << i)}


def recount():
    with gzip.open(ROOT / "screen.jsonl.gz", "rt") as stream:
        records = list(map(json.loads, stream))
    results = json.loads((ROOT / "screen.json").read_text())
    require(len(records) == 2048, "incomplete records")
    groups, totals, contrast, opportunities = [], {}, {}, Counter()
    for entry in records:
        rows = {int(v): r for v, r in entry["rows"].items()}
        points = {v: sum(len(ids(r[h][0])) for h in HISTORIES) for v, r in rows.items()}
        for eligible, chosen in entry["decisions"].values():
            groups.append(({NAMES[i] for i in eligible}, points))
            picked = chosen["paired"]
            opportunities["eligible"] += bool(eligible)
            opportunities["selected"] += picked >= 0
            opportunities["abstained_with_choice"] += bool(eligible) and picked < 0
            best = min(eligible, key=lambda i: results["best"].index(NAMES[i]), default=-1)
            for name, v in dict(chosen, fixed=best).items():
                for change, value in rows[v].items():
                    group = "primary" if change in HISTORIES else "stress"
                    total = totals.setdefault(group, {}).setdefault(name, Counter())
                    total["cases"] += 1
                    total["authorized"] += len(ids(value[4]))
                    total["prep_ns"] += value[2]
                    total["work_ns"] += value[2] + value[3]
                    for clock, label in enumerate(("gate", "charged")):
                        baseline = ids(rows[-1][change][clock])
                        actual = ids(value[clock])
                        total[label] += len(actual)
                        total[label + "_gain"] += len(actual - baseline)
                        total[label + "_loss"] += len(baseline - actual)
                        if name == "paired":
                            simple = ids(rows[-2][change][clock])
                            pair = contrast.setdefault(group, Counter())
                            pair[label + "_paired_only"] += len(actual - simple)
                            pair[label + "_isolated_only"] += len(simple - actual)
    for group, summary in totals.items():
        require(summary == results["totals"][group], "aggregate mismatch")
    require(len(groups) == 6144, "incomplete decisions")
    for group, cases, authorized in (("primary", 24576, 135168), ("stress", 73728, 337920)):
        for total in totals[group].values():
            require(total["cases"] == cases and total["authorized"] == authorized, "wrong denominator")

    # Directly score every priority order, with no pooling by eligibility.
    fixed = {}
    for order in permutations(NAMES):
        score = 0
        for pool, points in groups:
            for letter in order:
                if letter in pool:
                    score += points[NAMES.index(letter)]
                    break
            else:
                score += points[-1]
        fixed["".join(order)] = score
    require(fixed == results["fixed_scores"], "priority scores disagree")
    best = max(fixed, key=fixed.get)
    require(best == results["best"], "wrong winner")
    return dict(primary=totals["primary"], stress=totals["stress"], fixed=best,
                priority_orders=len(fixed), paired_vs_isolated=contrast,
                decisions=len(groups), opportunities=opportunities)


if __name__ == "__main__":
    print(json.dumps(recount(), indent=2, sort_keys=True))
