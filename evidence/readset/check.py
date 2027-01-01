"""Independent paired recount from stored effects and recorded response times."""

from collections import Counter, defaultdict
from fractions import Fraction
import json
from math import ceil, floor
from pathlib import Path
from runpy import run_path
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
reader = run_path(str(ROOT.parent / "routes" / "check.py"))
read_case, require = reader["read_case"], reader["require"]
INDICES = {0, 2, 55, 61}
RULES = {"serial", "atomic"}
CHANGED = {("VX",), ("VY",), ("VX", "VY")}
STRESS = {("VX", "A"), ("VX", "DX"), ("DATA",), ("VX", "DATA")}


def read_duration(archive, spec):
    trace = json.loads(archive.read(f"run-001/{spec['case']}/trace.json"))
    events, duration = trace["events"], 0
    for previous, event in zip(events, events[1:]):
        if previous[0] != "start" and event[0] != "reads":
            continue
        require(previous[0] == "start" and event[0] == "reads", "unmatched read set")
        _, i, kind, route, begin = previous
        require(type(i) is int and 0 <= i < 6 and route in ("D", "V"), "bad source")
        expected = ["ABCDEF"[i], "DATA", route + spec["jobs"][i][0]]
        require(event[:-1] == ["reads", expected], "wrong observed sources")
        duration += event[-1] - begin
    require(duration > 0, "missing read timing")
    return duration


def variation(groups, n):
    deviations = []
    for sample in groups.values():
        require(len(sample) == 6, "incomplete repeated history")
        center = median(map(Fraction, sample))
        deviations.extend(abs(t - center) / center for t in sample)
    require(len(deviations) == n, "wrong number of timed requests")
    return ceil(sorted(deviations)[ceil(Fraction(9 * n, 10)) - 1] * 1_000_000)


def recount():
    specs = [json.loads(line) for line in (ROOT / "cases.jsonl").read_text().splitlines()]
    require(len(specs) == len({s["case"] for s in specs}) == 256, "invalid registry")
    blocks = defaultdict(dict)
    with ZipFile(ROOT / "raw.zip") as archive, TemporaryDirectory() as tmp:
        require(len(archive.namelist()) == len(set(archive.namelist())), "duplicate members")
        store = Path(tmp).resolve() / "store"
        for spec in specs:
            key = spec["index"], spec["block"]
            rule = spec["rule"]
            require(rule in RULES and rule not in blocks[key], "duplicate or unknown arm")
            try:
                n, timely, wall = read_case(archive, spec, store)
                reads = read_duration(archive, spec)
            except (ValueError, KeyError, sqlite3.Error) as error:
                raise ValueError(f"{spec['case']}: {error}") from error
            blocks[key][rule] = (spec, n, timely, {"wall": wall, "reads": reads})

    require(set(blocks) == {(i, b) for i in INDICES for b in range(32)}, "wrong paired blocks")
    totals = defaultdict(lambda: defaultdict(Counter))
    times, ratios = defaultdict(lambda: defaultdict(list)), defaultdict(list)
    first = Counter()
    for (index, _), block in blocks.items():
        require(set(block) == RULES, "unpaired arms")
        reference, n, base, old = block["serial"]
        history = tuple(reference["changes"])
        first[index, history, next(iter(block))] += 1
        group = "unchanged" if not history else "changed" if history in CHANGED else "stress"
        for rule, (spec, count, delivered, clock) in block.items():
            require((spec["jobs"], spec["changes"], spec["repeat"], count) ==
                    (reference["jobs"], reference["changes"], reference["repeat"], n),
                    "different paired case inputs")
            totals[group][rule].update(cases=1, authorized=n, timely=len(delivered),
                                       gain=len(delivered - base), loss=len(base - delivered))
            if group != "stress":
                times[group, rule][index, history].append(clock["wall"])
                if rule == "atomic":
                    for metric in ("wall", "reads"):
                        ratios[group, metric].append(Fraction(old[metric] - clock[metric], old[metric]))

    expected = {(i, h, r): 1 if h in STRESS else 3 for i in INDICES
                for h in CHANGED | STRESS | {()} for r in RULES}
    require(first == expected, "unexpected histories or unbalanced arm order")
    variation_ppm, improvement_ppm = {}, {}
    for group, n in (("unchanged", 24), ("changed", 72)):
        variation_ppm[group] = {r: variation(times[group, r], n) for r in RULES}
        improvement_ppm[group] = {m: floor(median(ratios[group, m]) * 1_000_000)
                                  for m in ("wall", "reads")}
    return dict(totals=totals, variation_ppm=variation_ppm, improvement_ppm=improvement_ppm)


if __name__ == "__main__":
    print(json.dumps(recount(), indent=2, sort_keys=True))
