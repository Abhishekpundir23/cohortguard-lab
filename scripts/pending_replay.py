"""Recover authorized and timely customer sets from serialized writer evidence."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from statistics import median

from cohortguard.deadline import check
from cohortguard.resources import summarize
from .drain_inputs import compact
from .drain_replay import _load
from .eviction_replay import _same
from .pending_inputs import INDICES, REPEATS, RULES, registry
from .pending_screen import compare, counters
from .pending_trace import verify_case
from .storage_replay import p90

DIGEST = "ed5c6ec6aceb4a67c8da7c9d7121984409fa782e345df1e3a58c78eb1f4e16b0"


def verified_row(path, spec, small=False):
    trace, ledger = verify_case(path, spec, small)
    request, settled = trace["request"], trace["settled"]
    finishes = [None] * 6
    timely = early = 0
    for kind, i, _, _, _, _, end in trace["events"]:
        if kind == "commit":
            finishes[i] = end - request
            if finishes[i] <= spec["jobs"][i][2]:
                timely |= 1 << i
            if end <= settled:
                early |= 1 << i
    check(sum(1 << i for i, t in enumerate(finishes) if t is not None) == ledger["allowed"],
          "release mismatch")
    tickets = trace["transactions"][11:]
    return dict(**{k: spec[k] for k in ("case", "index", "scenario", "repeat", "rule")},
                **ledger, setup=trace["setup"], end=trace["end"], disk=trace["disk"],
                setup_ns=request - trace["setup"], wall_ns=trace["end"] - request,
                cpu_ns=trace["cpu_ns"], opening_ns=trace["origin"] - request,
                plan_ns=trace["decision"][1] - trace["decision"][0], plan=trace["plan"],
                launched=[i for i, _, stopped in trace["launches"] if not stopped],
                settlement_ns=settled - trace["origin"],
                overshoot_ns=settled - trace["origin"] - spec["delay_ns"],
                tickets=len(tickets), writer_ns=sum(t["released"] - t["admit"] for t in tickets),
                publication_wait_ns=sum(t["admit"] - t["arrival"] for t in tickets
                                        if t["lane"] == "grant"),
                finishes_ns=finishes, timely=timely, early=early)


def verify(directory):
    cases = registry()
    check(sha256("".join(map(compact, cases)).encode()).hexdigest() == DIGEST,
          "changed registry")
    names = {s["case"] for s in cases}
    check({p.name for p in directory.iterdir()} == names | {
        "ingestion.json", "before.json", "after.json"}, "incomplete batch")
    inputs = _load(directory / "ingestion.json")
    check(set(inputs) == set(map(str, INDICES)), "unexpected inputs")
    size = intake = 0
    for index in INDICES:
        jobs = next(s["jobs"] for s in cases if s["index"] == index)
        records = inputs[str(index)]
        check(len(records) == 6, "missing inputs")
        for i, record in enumerate(records):
            n = jobs[i][1] * 1048576
            size += n
            expected = [n, n // 256 * (31806 + 5 * i)]
            check(record["target"] == "ABCDEF"[i] and record["bytes"] == n
                  and record["partitions"] == n // 65536 and _same(record["answers"], [expected] * 2),
                  "wrong report data")
            for key in ("load_ns", "certify_ns", "compare_ns"):
                check(type(record[key]) is int and record[key] > 0, "invalid intake timing")
                intake += record[key]
    usage = summarize(_load(directory / "before.json"), _load(directory / "after.json"))
    check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64}
          and usage["cpu_delta_usec"] > 0 and not any(usage["memory_events_delta"].values())
          and size <= usage["memory_peak_bytes"] <= 268435456
          and (usage["pids_peak"] is None or usage["pids_peak"] <= 64), "resource limits")
    rows = []
    for spec in cases:
        row = verified_row(directory / spec["case"], spec)
        check(not rows or rows[-1]["end"] <= row["setup"], "overlapping requests")
        rows.append(row)
    return rows, dict(intake_ns=intake, detail_bytes=size, usage=usage)


def score(rows):
    totals, pairs = counters()
    groups, samples = defaultdict(dict), defaultdict(lambda: defaultdict(list))
    histories = defaultdict(lambda: defaultdict(Counter))
    losses, stats = [], defaultdict(Counter)
    for row in rows:
        rule = row["rule"]
        key = row["index"], row["scenario"], row["repeat"]
        check(rule in RULES and rule not in groups[key], "unexpected or repeated arm")
        groups[key][rule] = row
        samples[rule][key[:2]].append(row["wall_ns"])
    for group in groups.values():
        check(set(group) == set(RULES) and len({row["allowed"] for row in group.values()}) == 1,
              "unpaired cases")
        hits = {r: row["timely"] for r, row in group.items()}
        compare(hits, totals, pairs)
        for rule, row in group.items():
            lost = hits["wait"] & ~hits[rule]
            common = dict(cases=1, authorized=row["allowed"].bit_count(), early=row["early"].bit_count())
            totals[rule].update(common)
            stats[rule].update(launched=len(row["launched"]),
                               before_withdrawal=row["before"].bit_count(),
                               **{k: row[k] for k in ("setup_ns", "wall_ns", "cpu_ns", "plan_ns",
                                  "writer_ns", "publication_wait_ns", "observations", "captures",
                                  "released_bytes", "denied_bytes", "tickets")})
            histories[row["scenario"]][rule].update(**common, timely=hits[rule].bit_count(),
                                                    gain=(hits[rule] & ~hits["wait"]).bit_count(),
                                                    loss=lost.bit_count())
            if lost:
                losses.append(dict(case=row["case"], wait=group["wait"]["case"], rule=rule,
                                   lost=lost, scenario=row["scenario"]))
    variation = {}
    for rule in RULES:
        distances = []
        for times in samples[rule].values():
            check(len(times) == REPEATS, "missing repeat")
            center = median(times)
            distances.extend(Fraction(abs(t - center), center) for t in times)
        variation[rule] = ceil(p90(distances) * 1_000_000)
        for k in ("wall_ns", "plan_ns", "overshoot_ns", "publication_wait_ns"):
            stats[rule]["p90_" + k] = p90([r[k] for r in rows if r["rule"] == rule])
    return dict(totals=totals, pairwise=pairs, variation_ppm=variation,
                repeatable=all(v <= 60_000 for v in variation.values()),
                scenarios=histories, losses=losses, stats=stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--rows", type=Path, required=True)
    args = parser.parse_args()
    rows, details = verify(args.directory)
    with args.rows.open("x") as out:
        out.writelines(map(compact, rows))
    print(json.dumps({**details, **score(rows)}, indent=2, sort_keys=True))
