"""Replay all paired withdrawal schedules before computing deadline statistics."""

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
from .handoff_inputs import RULES, registry
from .handoff_trace import verify_case

DIGEST = "aa9f52ebafa93a5083b71e7c063bd620bc65b313d3bb078d4b89f70059534809"


def verify(directory):
    specs = registry()
    check(sha256("".join(map(compact, specs)).encode()).hexdigest() == DIGEST, "changed schedules")
    check({p.name for p in directory.iterdir()} ==
          {"before.json", "after.json", "ingestion.json", *(s["case"] for s in specs)},
          "incomplete evidence")
    inputs = _load(directory / "ingestion.json")
    check(len(inputs) == 6, "missing inputs")
    size, intake = 0, 0
    for i, record in enumerate(inputs):
        n = specs[0]["jobs"][i][1] * 1048576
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
    rows = [verify_case(directory / s["case"], s) for s in specs]
    return rows, dict(usage=usage, intake_ns=intake, detail_bytes=size)


def p90(values):
    return sorted(values)[(9 * len(values) + 9) // 10 - 1]


def score(rows):
    groups = defaultdict(dict)
    totals, costs, comparison = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    scenarios = defaultdict(lambda: defaultdict(Counter))
    wall, waits, deviations = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in rows:
        name, rule = row["scenario"], row["rule"]
        group = groups[name, row["repeat"]]
        check(rule not in group, "duplicate arm")
        group[rule] = row
        wall[name, rule].append(row["wall_ns"])
        waits[rule].extend(delta for _, delta in row["waits_ns"] if delta >= 0)
        stats = costs[rule]
        stats.update({key: row[key] for key in (
            "disk", "cpu_ns", "wall_ns", "setup_ns", "tickets", "captures",
            "observations", "released_bytes", "wait_match")})
        stats.update(row["counts"])
        stats["discarded_epoch_ns"] += row["costs_ns"].get("discarded_epoch", 0)
        stats["retries"] += sum(e == 2 for _, e, _, _ in row["replies"])
    for (name, repeat), block in groups.items():
        check(set(block) == set(RULES) and len({r["allowed"] for r in block.values()}) == 1,
              "unpaired outcomes")
        base, park = block["recheck"]["timely"], block["park"]["timely"]
        for rule, row in block.items():
            hit = row["timely"]
            numbers = dict(cases=1, authorized=row["allowed"].bit_count(), timely=hit.bit_count(),
                           gain=(hit & ~base).bit_count(), loss=(base & ~hit).bit_count(),
                           transfers=row["counts"].get("sent", 0), first_sent=row["first_sent"],
                           denied_bytes=row["denied_bytes"])
            totals[rule].update(numbers)
            scenarios[name][rule].update(numbers)
            if rule != "park":
                comparison[rule].update(gain=(park & ~hit).bit_count(), loss=(hit & ~park).bit_count())
    for (name, rule), samples in wall.items():
        check(len(samples) == 6, "incomplete repeats")
        center = median([Fraction(t) for t in samples])
        deviations[rule].extend(abs(t - center) / center for t in samples)
    spread = {r: ceil(p90(deviations[r]) * 1_000_000) for r in RULES}
    delays = {r: dict(n=len(waits[r]), median_ns=median(waits[r]), p90_ns=p90(waits[r]),
                      max_ns=max(waits[r])) for r in RULES}
    criteria = dict(repeatable=max(spread.values()) <= 60000,
                    no_loss=all(record["loss"] == 0 for record in comparison.values()),
                    positive_gain=all(record["gain"] > record["loss"]
                                      for record in comparison.values()))
    return dict(totals=totals, variation_ppm=spread, park_vs=comparison, costs=costs,
                notice_to_commit=delays, scenarios=scenarios, criteria=criteria,
                timing_pass=all(criteria.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--rows", type=Path)
    args = parser.parse_args()
    records, details = verify(args.directory)
    result = score(records)
    if args.rows:
        args.rows.write_text("".join(map(compact, records)))
    print(json.dumps({**details, **result}, indent=2, sort_keys=True))
