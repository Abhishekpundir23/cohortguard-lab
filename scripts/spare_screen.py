"""Generate a compact logical trace and verify every variant before counting."""

import argparse
from collections import Counter, defaultdict
from gzip import GzipFile
from itertools import permutations
import json
from pathlib import Path

from cohortguard.deadline import check
from .drain_inputs import TARGETS, compact
from .spare_inputs import PRIMARY, PROFILES, RULES, STRESS, WINDOWS, development
from .spare_oracle import choices, scores
from .spare_policy import ISOLATED, REACTIVE, Queue


def record(index, jobs, profile, replay=False):
    if replay:
        aux = [job[0] for job in jobs]
        spares = [i for i, s in enumerate(aux) if s and
                  (profile == "incidental" or s in aux[:i])]
    else:
        queue = Queue.prepare(jobs, profile)
        spares = queue.eligible(max(WINDOWS))
    rows = {}
    for v in [ISOLATED, REACTIVE, *spares]:
        rows[v] = {h: scores(jobs, profile, h, v) if replay else queue.forecast(h, v)
                   for h in PRIMARY + STRESS}
    decisions = {}
    for w in WINDOWS:
        if replay:
            eligible, picks = choices(jobs, profile, w, rows)
        else:
            eligible = queue.eligible(w)
            picks = {rule: queue.choose(rule, w) for rule in RULES}
        decisions[w] = eligible, picks
    return dict(index=index, profile=profile, rows=rows, decisions=decisions)


def generate(path):
    with path.open("xb") as raw, GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as out:
        for index, jobs in enumerate(development()):
            for profile in PROFILES:
                out.write(compact(record(index, jobs, profile)).encode())


def fixed_scores(records):
    """Pool primary credits by eligibility set so all 720 orders are cheap to score."""
    groups = defaultdict(Counter)
    for item in records:
        for eligible, _ in item["decisions"].values():
            for v in eligible or [REACTIVE]:
                groups[tuple(eligible)][v] += sum(item["rows"][v][h][0].bit_count() for h in PRIMARY)
    return {"".join(TARGETS[i] for i in perm):
            sum(counts[next((i for i in perm if i in pool), REACTIVE)]
                for pool, counts in groups.items()) for perm in permutations(range(len(TARGETS)))}


def add(counter, result, base):
    gate, charged, prep, elapsed, allowed = result
    check(allowed == base[-1] and not ((gate | charged) & ~allowed), "authority mismatch")
    counter["cases"] += 1
    counter["authorized"] += allowed.bit_count()
    counter["prep_ns"] += prep
    counter["work_ns"] += prep + elapsed
    for name, actual, old in (("gate", gate, base[0]), ("charged", charged, base[1])):
        counter[name] += actual.bit_count()
        counter[name + "_gain"] += (actual & ~old).bit_count()
        counter[name + "_loss"] += (old & ~actual).bit_count()


def count(records):
    fixed = fixed_scores(records)
    best = min(fixed, key=lambda p: (-fixed[p], p))
    totals = defaultdict(lambda: defaultdict(Counter))
    differences, prepared = Counter(), Counter()
    combined = []
    for item in records:
        for window, (eligible, picks) in item["decisions"].items():
            fixed_pick = min(eligible, key=lambda i: best.index(TARGETS[i]), default=REACTIVE)
            selected = dict(picks, fixed=fixed_pick)
            for name, pick in selected.items():
                prepared[name] += int(pick >= 0)
                for other in ("paired", "last_start"):
                    differences[f"{other}/{name}"] += int(pick != selected[other])
            combined.append((item, window, selected))
    for item, window, selected in combined:
        for h in PRIMARY + STRESS:
            groups = (["primary", item["profile"], str(window), "change-" + (h or "none")]
                      if h in PRIMARY else ["stress"])
            for name, pick in selected.items():
                outcome, base = item["rows"][pick][h], item["rows"][REACTIVE][h]
                for group in groups:
                    add(totals[group][name], outcome, base)
    check(totals["primary"]["fixed"]["gate"] == fixed[best], "wrong fixed selection")
    check(not totals["primary"]["paired"]["gate_loss"], "displaced a primary delivery")
    return dict(best=best, fixed_scores=fixed, totals=totals, decisions=len(combined),
                prepared=prepared, different=differences, records=len(records),
                variants_checked=sum(len(item["rows"]) * (len(PRIMARY) + len(STRESS))
                                     for item in records))


def replay(path):
    records = []
    with GzipFile(path, "rb") as stream:
        for index, jobs in enumerate(development()):
            for profile in PROFILES:
                expected = record(index, jobs, profile, replay=True)
                check(stream.readline() == compact(expected).encode(), f"mismatch {index} {profile}")
                records.append(expected)
        check(not stream.read(1) and len(records) == 2048, "unexpected screen size")
    return count(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--generate", action="store_true")
    args = parser.parse_args()
    if args.generate:
        generate(args.trace)
    print(json.dumps(replay(args.trace), sort_keys=True, indent=2))
