"""Finite worker-placement logic screen. No worker execution or elapsed timings."""

import argparse
from collections import Counter
import csv
import gzip
from itertools import combinations_with_replacement, permutations, product
import json
from pathlib import Path

from .placement_oracle import simulate
from .placement_policy import ACTIONS, Ready, losses, policies


# Count every offer including both common warmups.
GROUPS = {"unchanged": range(1), "during": range(1, 4), "after": range(4, 7),
          "modeled": range(7), "shifted": range(7, 10)}


def changes(names):
    return (None,) + tuple((source, t) for t in (10, 13, 15) for source in names)


def queues(names, length=3):
    if length not in (3, 4):
        raise ValueError("unsupported queue length")
    passes = (1, 2) if length == 3 else (1,)
    for order in product(names[:2], repeat=length):
        if len(set(order)) != 2:
            continue
        for work in product(passes, repeat=length):
            for deadlines in combinations_with_replacement(range(14, 22), length):
                for focus in (11, 14):
                    yield Ready(names, tuple(zip(order, work, deadlines)), focus)


def scores(ready):
    """Simulate each distinct action once per input, regardless of policy ties."""
    return {
        action: tuple(sum(row[3] for row in simulate(ready.names, ready.jobs,
                                                   ready.focus_deadline, action, event))
                      for event in changes(ready.names))
        for action in ACTIONS
    }


def reconcile(ready, results):
    """Compare the closed-form differential with every modeled event contrast."""
    left, right = losses(ready)
    reload_delta = right.reload - left.reload
    expected = (0, -left.retry, right.retry, reload_delta, 0, 0, reload_delta)
    actual = tuple(a - b for a, b in zip(results["mix0"], results["mix1"]))
    if actual[:7] != expected:
        raise ValueError(f"projection mismatch {ready}: {actual} vs {expected}")
    later = 1 - ready.names.index(ready.jobs[0][0])
    if any(results[f"mix{later}"][i] < results[f"mix{1-later}"][i] for i in (3, 6)):
        raise ValueError("a later first use delayed more timely reports")


def describe(ready):
    return dict(order="".join(s for s, _, _ in ready.jobs),
                work="".join(str(w) for _, w, _ in ready.jobs),
                deadlines=" ".join(str(d) for _, _, d in ready.jobs), focus=ready.focus_deadline)


def run(directory, length=3):
    directory.mkdir(parents=True, exist_ok=False)
    canonical = tuple("ABC")
    first = next(queues(canonical, length))
    names = tuple(policies(first))
    totals = {group: {p: Counter() for p in names} for group in GROUPS}
    distinct, choice, tied, count = Counter(), Counter(), 0, 0
    witnesses = {}
    fields = [*describe(first), "reload0", "retry0", "reload1", "retry1", *names, *ACTIONS]
    with gzip.open(directory / "rows.csv.gz", "xt", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        # The order of the three roles is fixed. All six labelings must agree.
        # Store one canonical row and count its equivalent relabelings only once.
        for variants in zip(*(queues(n, length) for n in permutations(canonical)), strict=True):
            ready = variants[0]
            selections = policies(ready)
            results = scores(ready)
            reconcile(ready, results)
            for other in variants[1:]:
                if policies(other) != selections or scores(other) != results:
                    raise ValueError("source label dependence")
            count += 1
            left, right = losses(ready)
            writer.writerow(dict(describe(ready), reload0=left.reload, retry0=left.retry,
                                 reload1=right.reload, retry1=right.retry, **selections,
                                 **{k: " ".join(map(str, v)) for k, v in results.items()}))
            pick = selections["both"]
            choice[pick] += 1
            expected = {a: sum(values[:7]) for a, values in results.items()}
            if expected[pick] != max(expected["mix0"], expected["mix1"]):
                raise ValueError("suboptimal modeled sharing choice")
            tied += expected["mix0"] == expected["mix1"]
            for policy, action in selections.items():
                distinct[policy] += action != pick
                for group, indices in GROUPS.items():
                    cell = totals[group][policy]
                    for i in indices:
                        a, b = results[pick][i], results[action][i]
                        cell["credits"] += b
                        cell["wins" if a > b else "losses" if a < b else "ties"] += 1
                        if policy == "next_use" and a != b:
                            key = f"{group}_{'win' if a > b else 'loss'}"
                            witnesses.setdefault(key, dict(describe(ready), index=i, both=pick,
                                                           next_use=action, scores=[a, b]))
    report = dict(queues=count, labelings=6, tail_length=length, choices=choice, tied_modeled_shares=tied,
                  different_actions=distinct, comparisons=totals, first_examples=witnesses)
    (directory / "summary.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--length", type=int, choices=(3, 4), default=3)
    options = parser.parse_args()
    report = run(options.directory, options.length)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
