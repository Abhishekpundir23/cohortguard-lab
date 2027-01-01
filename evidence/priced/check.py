"""Recount paired deliveries and timing variation without importing the planner."""

from collections import Counter, defaultdict
from fractions import Fraction
import json
from math import ceil
from pathlib import Path
from runpy import run_path
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
# This reader checks committed effects against archived replies and grant changes.
reader = run_path(str(ROOT.parent / "routes" / "check.py"))
read_case, require = reader["read_case"], reader["require"]
RULES = {"reactive", "count", "preserve", "seven", "guard", "fixed"}
INDICES = {0, 2, 55, 57, 61}
SINGLE = {("VX",), ("VY",), ("DX",), ("DY",)}
STRESS = {("VX", "VY"), ("VX", "DX"), ("VX", "A"), ("DATA",), ("VX", "DATA")}


def deviation_ppm(groups, expected):
    deviations = []
    for times in groups.values():
        require(len(times) == 3, "wrong number of repeats")
        center = median(times)
        deviations.extend(Fraction(abs(t - center), center) for t in times)
    require(len(deviations) == expected, "incomplete samples")
    rank = ceil(Fraction(9 * expected, 10))
    return ceil(sorted(deviations)[rank - 1] * 1_000_000)


def recount():
    specs = [json.loads(line) for line in (ROOT / "cases.jsonl").read_text().splitlines()]
    require(len(specs) == len({s["case"] for s in specs}) == 600, "invalid case registry")
    blocks = defaultdict(dict)
    with ZipFile(ROOT / "raw.zip") as archive, TemporaryDirectory() as tmp:
        store = Path(tmp).resolve() / "store"
        for spec in specs:
            key = spec["index"], spec["block"]
            rule = spec["rule"]
            require(rule in RULES and rule not in blocks[key], "duplicate or unknown rule")
            try:
                n, delivered, wall = read_case(archive, spec, store)
            except (KeyError, ValueError, sqlite3.Error) as error:
                raise ValueError(f"{spec['case']}: {error}") from error
            blocks[key][rule] = (tuple(spec["changes"]), spec["jobs"], n, delivered, wall)

    require(set(blocks) == {(i, b) for i in INDICES for b in range(20)}, "wrong blocks")
    totals = defaultdict(lambda: defaultdict(Counter))
    unchanged, changed = defaultdict(list), defaultdict(list)
    histories = Counter()
    for (index, _), block in blocks.items():
        require(set(block) == RULES, "unmatched rules")
        changes, jobs, n, baseline, _ = block["reactive"]
        histories[index, changes] += 1
        group = "unchanged" if not changes else "single" if changes in SINGLE else "stress"
        for rule, (history, queue, count, actual, wall) in block.items():
            require((history, queue, count) == (changes, jobs, n), "unpaired cases")
            totals[group][rule].update(cases=1, authorized=n, timely=len(actual),
                                       gain=len(actual - baseline), loss=len(baseline - actual))
            if not changes:
                unchanged[index, rule].append(wall)
            elif changes in SINGLE:
                changed[index, rule, changes].append(wall)
    expected = {(i, h): 1 if h in STRESS else 3 for i in INDICES for h in SINGLE | STRESS | {()}}
    require(histories == expected, "missing or unexpected history")
    return dict(totals=totals, p90_ppm=deviation_ppm(unchanged, 90),
                changed_p90_ppm=deviation_ppm(changed, 360))


if __name__ == "__main__":
    print(json.dumps(recount(), sort_keys=True, indent=2))
