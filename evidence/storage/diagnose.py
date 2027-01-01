"""Exploratory slack, absolute dispersion and withdrawal delays, without retiming replies."""

from collections import Counter, defaultdict
from fractions import Fraction
import json
from math import ceil
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent


def rows(name):
    return [json.loads(line) for line in (ROOT / name).read_text().splitlines()]


def p90(values):
    return sorted(values)[ceil(Fraction(len(values) * 9, 10)) - 1]


def diagnose():
    grouped = defaultdict(list)
    specs = rows("cases.jsonl")
    for spec, row in zip(specs, rows("rows.jsonl"), strict=True):
        if spec["case"] != row["case"] or spec["storage"] != row["storage"]:
            raise ValueError("case mismatch")
        grouped[spec["storage"], spec["scenario"]].append((spec, row))
    result = defaultdict(dict)
    for (store, history), items in grouped.items():
        walls = [r["wall_ns"] for _, r in items]
        center = median(map(Fraction, walls))
        absolute = [abs(t - center) for t in walls]
        outside = [r["case"] for (_, r), delta in zip(items, absolute)
                   if delta > center * Fraction(6, 100)]
        replies, routes, waits = [], Counter(), []
        for spec, row in items:
            timely = 0
            for i, epoch, route, elapsed in row["replies"]:
                deadline = spec["jobs"][i][2]
                slack = deadline - elapsed
                if slack >= 0:
                    timely |= 1 << i
                replies.append(dict(case=row["case"], customer="ABCDEF"[i], epoch=epoch,
                                    deadline_ns=deadline, elapsed_ns=elapsed, slack_ns=slack))
                routes[route] += 1
            if timely != row["timely"]:
                raise ValueError("bad deadline mask")
            waits.extend(delta for _, delta in row["waits_ns"])
        result[store][history] = dict(
            p90_absolute_ns=float(p90(absolute)), outside=outside, routes=routes,
            tightest=min(replies, key=lambda r: r["slack_ns"], default=None),
            median_slack_ns=median(r["slack_ns"] for r in replies) if replies else None,
            notice_p90_ns=p90(waits) if waits else None)
    return result


if __name__ == "__main__":
    print(json.dumps(diagnose(), indent=2, sort_keys=True))
