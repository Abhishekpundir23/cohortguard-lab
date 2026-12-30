"""Verify the logical service histories across all frozen development queues."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from cohortguard.deadline import check
from .drain_inputs import compact
from .route_inputs import PRIMARY, RULES, STRESS, development
from .route_oracle import choices, evaluate
from .route_policy import choose, predict, search


def row(index, jobs, independent=False):
    if independent:
        plans = choices(jobs)
        score = evaluate
    else:
        plans = {name: choose(jobs, name) for name in RULES if name not in ("count", "preserve")}
        plans.update(search(jobs))
        score = predict
    results = []
    for changes in PRIMARY + STRESS:
        outputs = {rule: score(jobs, plans[rule], changes, rule == "cheap") for rule in RULES}
        results.append(dict(changes=changes, outputs=outputs))
    return dict(index=index, jobs=jobs, plans=plans, histories=results)


def summarize(records):
    totals = defaultdict(lambda: defaultdict(Counter))
    plans = defaultdict(Counter)
    differences = Counter()
    first = {}
    for record in records:
        candidates = record["plans"]
        for name, (routes, spare) in candidates.items():
            plans[name]["all_views"] += int(routes == "VVVVVV")
            plans[name]["with_detail"] += int("D" in routes)
            plans[name]["spares"] += int(spare >= 0)
            plans[name]["detail_copies"] += routes.count("D") + int(spare >= 0 and routes[spare] == "V")
            for other in ("count", "preserve"):
                if candidates[other] != candidates[name]:
                    differences[f"{other}/{name}"] += 1
                    first.setdefault(f"{other}/{name}", record["index"])
                else:
                    differences[f"{other}/{name}"] += 0
        for item in record["histories"]:
            h, out = item["changes"], item["outputs"]
            base = out["reactive"][1]
            groups = ["primary", "single" if h else "unchanged"] if h in PRIMARY else ["stress"]
            for rule, (_, timely, allowed, prep, finish) in out.items():
                check(not (timely & ~allowed) and allowed == out["reactive"][2], "invalid mask")
                for group in groups:
                    summary = totals[group][rule]
                    summary["cases"] += 1
                    summary["authorized"] += allowed.bit_count()
                    summary["timely"] += timely.bit_count()
                    summary["gain"] += (timely & ~base).bit_count()
                    summary["loss"] += (base & ~timely).bit_count()
                    summary["prep_ns"] += prep
                    summary["wall_ns"] += finish
    check(totals["primary"]["preserve"]["loss"] == 0, "lost protected identity")
    return dict(queues=len(records), choices=plans, differences=differences, first=first, totals=totals)


def verify(path, generate=False):
    if generate:
        with path.open("x") as stream:
            for n, jobs in enumerate(development()):
                stream.write(compact(row(n, jobs)))
    records = []
    with path.open("rb") as stream:
        for n, jobs in enumerate(development()):
            reference = row(n, jobs, independent=True)
            check(stream.readline() == compact(reference).encode(), f"wrong history for queue {n}")
            records.append(reference)
        check(len(records) == 128 and not stream.read(1), "wrong screen size")
    return summarize(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--generate", action="store_true")
    args = parser.parse_args()
    print(json.dumps(verify(args.path, args.generate), indent=2, sort_keys=True))
