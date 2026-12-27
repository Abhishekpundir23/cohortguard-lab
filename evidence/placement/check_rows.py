"""Recount paired credits and ties directly from the canonical action tables."""

from collections import Counter
import csv
import gzip
import json
from pathlib import Path


def recount(folder):
    summary = json.loads((folder / "summary.json").read_bytes())
    policies = summary["different_actions"]
    groups = dict(unchanged=slice(1), during=slice(1, 4), after=slice(4, 7),
                  modeled=slice(7), shifted=slice(7, 10))
    totals = {g: {p: Counter() for p in policies} for g in groups}
    changed = Counter()
    gap = Counter()
    seen = set()
    with gzip.open(folder / "rows.csv.gz", "rt") as f:
        for row in csv.DictReader(f):
            key = tuple(row[k] for k in ("order", "work", "deadlines", "focus"))
            if key in seen:
                raise ValueError("duplicate queue")
            seen.add(key)
            scores = {a: list(map(int, row[a].split())) for a in ("mix0", "mix1", "clean0", "clean1")}
            if any(len(v) != 10 for v in scores.values()):
                raise ValueError("incomplete decision table")
            candidate = scores[row["both"]]
            for policy in policies:
                control = scores[row[policy]]
                changed[policy] += row[policy] != row["both"]
                for group, indices in groups.items():
                    cell = totals[group][policy]
                    cell["credits"] += sum(control[indices])
                    for left, right in zip(candidate[indices], control[indices]):
                        delta = left - right
                        cell["ties" if delta == 0 else "wins" if delta > 0 else "losses"] += 1
            best_reset = max(sum(scores[a][:7]) for a in ("clean0", "clean1"))
            gap["queues_where_reset_beats_sharing"] += best_reset > sum(candidate[:7])
            gap["modeled_mix_ties"] += sum(scores["mix0"][:7]) == sum(scores["mix1"][:7])
    if (len(seen) != summary["queues"] or dict(changed) != policies
            or totals != summary["comparisons"] or gap["modeled_mix_ties"] != summary["tied_modeled_shares"]):
        raise ValueError("summary mismatch")
    return dict(gap, queues=len(seen), credits_all_ten={
        p: totals["modeled"][p]["credits"] + totals["shifted"][p]["credits"] for p in policies})


if __name__ == "__main__":
    root = Path(__file__).parent
    print(json.dumps({k: recount(root / k) for k in ("three", "four")}, indent=2, sort_keys=True))
