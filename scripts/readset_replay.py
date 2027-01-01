"""Replay the paired experiment and apply the frozen timing criteria."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from fractions import Fraction
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
import sqlite3
from statistics import median

from cohortguard.deadline import check
from cohortguard.resources import summarize
from .drain_inputs import compact
from .drain_replay import _load
from .eviction_replay import _same
from .readset_inputs import PRIMARY, RULES, registry
from .readset_trace import verify_case

DIGEST = "6e5059ba08959900db951f4b5db0eac82b51af721568f8bfac38d9649a0f79ef"
GROUPS = ("unchanged", "changed")


def logical(directory):
    """Compare mutation order and content independently of clock values."""
    uri = (directory / "ledger.sqlite").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        events = []
        for sequence, kind, raw in db.execute(
                "SELECT sequence,kind,data FROM authority_events ORDER BY sequence"):
            payload = json.loads(raw)
            payload.pop("checked_at", None)
            payload.pop("captured_at", None)
            events.append((sequence, kind, payload))
        effects = db.execute(
            "SELECT effect_id,job_id,payload FROM effects ORDER BY effect_id").fetchall()
    return events, effects


def verify_pair(directory, pair, small=False):
    check(len(pair) == 2 and {s["rule"] for s in pair} == set(RULES), "unpaired rules")
    for key in ("index", "block", "jobs", "changes", "repeat"):
        check(pair[0][key] == pair[1][key], "unmatched input")
    rows, histories = [], []
    for spec in pair:
        path = directory / spec["case"]
        check({p.name for p in path.iterdir()} == {"trace.json", "ledger.sqlite"}, "extra files")
        rows.append(verify_case(path, spec, small))
        histories.append(logical(path))
    check(histories[0] == histories[1], "authority or payload mismatch")
    old, new = sorted(rows, key=lambda r: RULES.index(r["rule"]))
    check([r[:-1] for r in old["responses"]] == [r[:-1] for r in new["responses"]]
          and old["allowed"] == new["allowed"], "different attempts")
    captures = len(old["builds"])
    check(captures == len(new["builds"]) == new["read_tickets"]
          and old["read_tickets"] == captures * 3
          and old["tickets"] - new["tickets"] == captures * 2, "wrong transaction count")
    return rows


def verify(directory):
    cases = registry()
    check(sha256("".join(map(compact, cases)).encode()).hexdigest() == DIGEST, "registry changed")
    check({p.name for p in directory.iterdir()} ==
          {"before.json", "after.json", "ingestion.json", *(s["case"] for s in cases)},
          "wrong batch contents")
    inputs = _load(directory / "ingestion.json")
    examples = {str(s["index"]): s for s in cases}
    check(inputs.keys() == examples.keys(), "missing pool")
    intake_ns, largest = 0, 0
    for key, group in inputs.items():
        check(len(group) == 6, "missing source")
        total = 0
        for i, row in enumerate(group):
            n = examples[key]["jobs"][i][1] * 1048576
            expected = [n, n // 256 * (31806 + 5 * i)]
            check(row["target"] == "ABCDEF"[i] and row["bytes"] == n and
                  row["partitions"] == n // 65536 and _same(row["answers"], [expected] * 2),
                  "ingestion mismatch")
            total += n
            for stage in ("load_ns", "certify_ns", "compare_ns"):
                check(type(row[stage]) is int and row[stage] > 0, "missing setup timing")
                intake_ns += row[stage]
        largest = max(largest, total)
    usage = summarize(_load(directory / "before.json"), _load(directory / "after.json"))
    check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64}
          and usage["cpu_delta_usec"] > 0 and not any(usage["memory_events_delta"].values())
          and largest <= usage["memory_peak_bytes"] <= 268435456
          and (usage["pids_peak"] is None or usage["pids_peak"] <= 64), "unexpected resource usage")
    rows = []
    for i in range(0, len(cases), 2):
        rows.extend(verify_pair(directory, cases[i:i + 2]))
    return rows, dict(resources=usage, intake_ns=intake_ns, largest_pool=largest)


def variation(samples):
    """Use doubled deltas to represent the exact midpoint of the two middle runs."""
    deviations, outliers = defaultdict(list), []
    for (group, rule, index, history), rows in samples.items():
        check(len(rows) == 6 and {r["repeat"] for r in rows} == set(range(6)), "bad replicates")
        a, b = sorted(rows, key=lambda row: row["costs_ns"]["wall"])[2:4]
        twice = a["costs_ns"]["wall"] + b["costs_ns"]["wall"]
        for row in rows:
            costs = row["costs_ns"]
            distance = Fraction(abs(2 * costs["wall"] - twice), twice)
            deviations[group, rule].append(distance)
            if distance > Fraction(6, 100):
                delta = {k: 2 * t - a["costs_ns"][k] - b["costs_ns"][k] for k, t in costs.items()
                         if k not in ("wall", "grants", "cpu")}
                check(sum(delta.values()) == 2 * costs["wall"] - twice, "lost time")
                outliers.append(dict(group=group, rule=rule, case=row["case"],
                                     reference=[a["case"], b["case"]], twice_delta_ns=delta,
                                     largest=max(delta, key=lambda key: abs(delta[key]))))
    result = defaultdict(dict)
    for (group, rule), values in deviations.items():
        rank = ceil(Fraction(len(values) * 9, 10))
        result[group][rule] = ceil(sorted(values)[rank - 1] * 1_000_000)
    return result, outliers


def score(rows):
    totals = defaultdict(lambda: defaultdict(Counter))
    costs = defaultdict(lambda: defaultdict(Counter))
    stats, samples, ratios = defaultdict(Counter), defaultdict(list), defaultdict(list)
    for i in range(0, len(rows), 2):
        pair = sorted(rows[i:i + 2], key=lambda r: RULES.index(r["rule"]))
        old, new = pair
        history = tuple(old["changes"])
        group = "unchanged" if not history else "changed" if history in PRIMARY else "stress"
        for row in pair:
            rule, hit = row["rule"], row["timely"]
            totals[group][rule].update(cases=1, authorized=row["allowed"].bit_count(),
                                       timely=hit.bit_count(), gain=(hit & ~old["timely"]).bit_count(),
                                       loss=(old["timely"] & ~hit).bit_count())
            stats[rule].update(row["counts"])
            stats[rule].update(tickets=row["tickets"], read_tickets=row["read_tickets"],
                               ledger_bytes=row["disk"], captures=len(row["builds"]))
            costs[group][rule].update(row["costs_ns"])
            if group != "stress":
                samples[group, rule, row["index"], history].append(row)
        if group != "stress":
            for key in ("wall", "reads"):
                base = old["costs_ns"][key]
                ratios[group, key].append(Fraction(base - new["costs_ns"][key], base))
    spread, outliers = variation(samples)
    change = {g: {k: floor(median(ratios[g, k]) * 1_000_000) for k in ("wall", "reads")}
              for g in GROUPS}
    criteria = dict(repeatable=all(spread[g][r] <= 60_000 for g in GROUPS for r in RULES),
                    read_time=all(change[g]["reads"] >= 150_000 for g in GROUPS),
                    wall_time=all(change[g]["wall"] >= 50_000 for g in GROUPS),
                    no_losses=all(totals[g]["atomic"]["loss"] == 0 for g in GROUPS),
                    positive_gain=sum(totals[g]["atomic"]["timely"] -
                                      totals[g]["serial"]["timely"] for g in GROUPS) > 0)
    return dict(totals=totals, variation_ppm=spread, improvement_ppm=change, criteria=criteria,
                timing_pass=all(criteria.values()), counts=stats, costs_ns=costs, outliers=outliers)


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
