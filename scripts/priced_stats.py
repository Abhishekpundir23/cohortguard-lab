"""Paired deadline, timing and resource checks on verified cases."""

from collections import Counter, defaultdict
from fractions import Fraction
from math import ceil
from statistics import median

from cohortguard.deadline import check
from .route_inputs import PRIMARY


def aggregate(rows):
    controls = {(r["index"], r["block"]): r for r in rows if r["rule"] == "reactive"}
    totals = defaultdict(lambda: defaultdict(Counter))
    groups = defaultdict(list)
    decisions = defaultdict(Counter)
    for r in rows:
        h, rule = tuple(r["changes"]), r["rule"]
        group = "stress" if h not in PRIMARY else ("single" if h else "unchanged")
        base = controls[r["index"], r["block"]]
        check(r["allowed"] == base["allowed"] and h == tuple(base["changes"]), "mismatched block")
        totals[group][rule].update(cases=1, authorized=r["allowed"].bit_count(),
                                   timely=r["timely"].bit_count(),
                                   gain=(r["timely"] & ~base["timely"]).bit_count(),
                                   loss=(base["timely"] & ~r["timely"]).bit_count())
        if group != "stress":
            groups[group, rule, r["index"], h].append(r)
        decisions[rule].update(cases=1, proposed=int(r["proposal"][0] != "VVVVVV"),
                               switched=int(r["plan"][0] != "VVVVVV"),
                               over=int(r["over"]), spares=int(r["plan"][1] != -1))

    ratios = defaultdict(list)
    outliers = []
    for (group, rule, index, history), triplet in groups.items():
        check(len(triplet) == 3 and {r["repeat"] for r in triplet} == {0, 1, 2}, "wrong repeats")
        middle = sorted(triplet, key=lambda r: r["costs_ns"]["wall"])[1]
        center = middle["costs_ns"]
        for row in triplet:
            costs = row["costs_ns"]
            deviation = Fraction(abs(costs["wall"] - center["wall"]), center["wall"])
            ratios[group].append(deviation)
            if deviation > Fraction(6, 100):
                stages = {k: costs[k] - center[k] for k in costs if k not in ("wall", "grants", "cpu")}
                check(sum(stages.values()) == costs["wall"] - center["wall"], "stage drift")
                outliers.append(dict(case=row["case"], reference=middle["case"], group=group,
                                     rule=rule, delta_ns=stages, largest=max(stages, key=lambda k: abs(stages[k]))))
    p90 = {}
    for group, n in (("unchanged", 90), ("single", 360)):
        check(len(ratios[group]) == n, "timing sample count")
        p90[group] = ceil(sorted(ratios[group])[9*n//10 - 1] * 1_000_000)
    for rule in decisions:
        selected = [r["selection_ns"] for r in rows if r["rule"] == rule]
        decisions[rule]["median_ns"] = median(selected)
    return dict(totals=totals, p90_ppm=p90["unchanged"], changed_p90_ppm=p90["single"],
                repeatable=max(p90.values()) <= 60_000, outliers=outliers, decisions=decisions)
