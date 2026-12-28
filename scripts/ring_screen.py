"""Run the frozen matched-overlap comparison using logical ticks."""

import argparse
from collections import Counter
import gzip
from itertools import combinations_with_replacement, product
import json
from pathlib import Path

from .ring_oracle import simulate
from .ring_policy import ACTIONS, Ready, estimate, policies, restricted, rotations


NAMES = tuple("ABEC")
GROUPS = {"unchanged": range(1), "during": range(1, 5), "after": range(5, 9),
          "modeled": range(9), "shifted": range(9, 13)}


def changes(names):
    return (None,) + tuple((s, t) for t in (26, 29, 31) for s in names)


def queues(length):
    if length not in (3, 4):
        raise ValueError("unsupported length")
    for order in product(NAMES[:3], repeat=length):
        if len(set(order)) != 3:
            continue
        for work in product((1, 2) if length == 3 else (1,), repeat=length):
            for deadlines in combinations_with_replacement(range(30, 38), length):
                for focus in (27, 30):
                    yield Ready(NAMES, tuple(zip(order, work, deadlines)), focus)


def evaluate(ready):
    common = restricted(ready)
    choices = {"restricted": [common, common]}
    scores = []
    for old in rotations(ready.names):
        forecast = estimate(ready, old)
        for name, action in policies(ready, old, forecast).items():
            choices.setdefault(name, []).append(action)
        # After selecting all rules for this history, evaluate every action
        # including the four shifted events that never enter forecasts.
        by_action = {}
        for action in ACTIONS:
            values = [sum(r[3] for r in simulate(ready.names, old, ready.jobs,
                                                  ready.focus_deadline, action, event))
                      for event in changes(ready.names)]
            if sum(values[:9]) != forecast[action]:
                raise ValueError(f"forecast mismatch {ready} {old} {action} {values} {forecast}")
            by_action[action] = values
        scores.append(by_action)
    return dict(jobs=ready.jobs, focus_deadline=ready.focus_deadline, scores=scores, choices=choices)


def optimal(totals):
    best = max(totals.values())
    return {a for a in totals if totals[a] == best}


def analyze(scores, pairs):
    sums = [{a: sum(v[:9]) for a, v in table.items()} for table in scores]
    joint = {a: sum(t[a] for t in sums) for a in ACTIONS}
    common = optimal(joint)
    left, right = [optimal(t) for t in sums]
    gap = sum(max(t.values()) for t in sums) - max(joint.values())
    strict = left.isdisjoint(right) and len(left) == len(right) == 1
    if (gap > 0) != left.isdisjoint(right):
        raise AssertionError("inconsistent optimum sets")
    pairs["queues"] += 1
    pairs["disjoint"] += gap > 0
    pairs["unique_switch"] += strict
    pairs["gain"] += gap
    pairs["joint_ties"] += len(common) > 1
    pairs["informed_ties"] += len(left) > 1 or len(right) > 1
    for name, bound in (("min", min), ("max", max)):
        pairs["restricted_shifted_" + name] += bound(sum(sum(t[a][9:]) for t in scores) for a in common)
        pairs["informed_shifted_" + name] += sum(bound(sum(t[a][9:]) for a in opts)
                                                for t, opts in zip(scores, (left, right), strict=True))
    return strict, gap


def summarize(stream, length):
    pairs = Counter()
    totals = {group: {} for group in GROUPS}
    actions = {}
    witness = None
    for ready in queues(length):
        row = evaluate(ready)
        stream.write(json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n")
        scores, choices = row["scores"], row["choices"]
        priority = analyze(scores, pairs)
        if length == 3 and (witness is None or priority > witness[0]):
            witness = priority, row
        pairs["local_matches"] += choices["local"] == choices["informed"]
        for rule, selected in choices.items():
            actions.setdefault(rule, Counter()).update(selected)
            for h, action in enumerate(selected):
                values = scores[h][action]
                baseline = scores[h][choices["restricted"][h]]
                for group, indices in GROUPS.items():
                    counts = totals[group].setdefault(rule, Counter())
                    for i in indices:
                        counts["credits"] += values[i]
                        delta = values[i] - baseline[i]
                        counts["wins" if delta > 0 else "losses" if delta < 0 else "ties"] += 1
    result = dict(pairs=pairs, actions=actions, versus_restricted=totals)
    if witness is not None:
        result["diagnostic"] = witness[1]
    return result


def run(directory):
    directory.mkdir(parents=True, exist_ok=False)
    with gzip.open(directory / "rows.jsonl.gz", "xt", encoding="utf-8") as stream:
        for n in (3, 4):
            summary = summarize(stream, n)
            (directory / f"length-{n}.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
            print(n, summary["pairs"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    run(parser.parse_args().directory)
