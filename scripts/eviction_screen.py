"""Compare fixed actions on paired histories. Logical ticks, no elapsed timings."""

import argparse
from collections import Counter
import gzip
from itertools import combinations_with_replacement, product
import json
from pathlib import Path

from .eviction_fixture import changes, histories
from .eviction_oracle import simulate
from .eviction_policy import informed, one_bit, prior, project, restricted
from .placement_policy import ACTIONS, Ready

GROUPS = {"unchanged": range(1), "during": range(1, 5), "after": range(5, 9),
          "modeled": range(9), "shifted": range(9, 13)}


def queues(names, length):
    if length not in (2, 3):
        raise ValueError("unsupported length")
    for order in product(names[:2], repeat=length):
        if len(set(order)) != 2:
            continue
        for work in product((1, 2), repeat=length):
            for deadlines in combinations_with_replacement(range(22, 30), length):
                for focus in (19, 22):
                    yield Ready(names[:3], tuple(zip(order, work, deadlines)), focus)


def evaluate(ready, spare):
    names = (*ready.names, spare)
    common = prior(ready)
    common.update(fewer_origins=common["next_use"], restricted=restricted(ready, spare))
    choices = {key: [action, action] for key, action in common.items()}
    scores = []
    for old in histories(names):
        origins = tuple({name, evicted} for name, evicted in zip(names[:2], old, strict=True))
        overlap = ready.names[1] in origins[0]
        adaptive = {
            "informed": informed(ready, spare, origins),
            "one_bit": one_bit(ready, spare, overlap),
            "mix_overlap": "mix0" if overlap else "mix1",
            "mix_other": "mix1" if overlap else "mix0",
        }
        for key, action in adaptive.items():
            choices.setdefault(key, []).append(action)
        # Evaluate fixed decisions after scheduling. No per-event reselection.
        values = {}
        for action in ACTIONS:
            values[action] = [sum(row[3] for row in simulate(names, old, ready.jobs,
                                                              ready.focus_deadline, action, event))
                              for event in changes(names)]
            if tuple(values[action][:9]) != project(ready, spare, origins, action):
                raise ValueError(f"projection mismatch {ready} {old} {action}")
        scores.append(values)
    return dict(focus_deadline=ready.focus_deadline, jobs=ready.jobs, choices=choices, scores=scores)


def optimal(scores):
    best = max(scores.values())
    return {action for action, score in scores.items() if score == best}


def summarize(stream, length):
    paired = Counter()
    totals = {group: {} for group in GROUPS}
    uses = {}
    for row in (evaluate(r, "D") for r in queues(tuple("ABCD"), length)):
        stream.write(json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n")
        choices, scores = row["choices"], row["scores"]
        ideals = [optimal({a: sum(v[:9]) for a, v in by_action.items()}) for by_action in scores]
        joint = optimal({a: sum(sum(s[a][:9]) for s in scores) for a in ACTIONS})
        paired["queues"] += 1
        paired["disjoint"] += ideals[0].isdisjoint(ideals[1])
        paired["unique_switch"] += ideals[0].isdisjoint(ideals[1]) and all(len(i) == 1 for i in ideals)
        paired["joint_ties"] += len(joint) > 1
        paired["changed_choice"] += len(set(choices["informed"])) > 1
        paired["one_bit_matches"] += choices["informed"] == choices["one_bit"]
        # Post-hoc sensitivity only. No shifted events enter the policies.
        alternatives = [sum(sum(s[a][9:]) for s in scores) for a in joint]
        paired["restricted_shifted_min"] += min(alternatives)
        paired["restricted_shifted_max"] += max(alternatives)
        for rule, selected in choices.items():
            uses.setdefault(rule, Counter()).update(selected)
            for group, indices in GROUPS.items():
                counts = totals[group].setdefault(rule, Counter())
                for h, action in enumerate(selected):
                    for i in indices:
                        value = scores[h][action][i]
                        baseline = scores[h][choices["restricted"][h]][i]
                        counts["credits"] += value
                        counts["wins" if value > baseline else "losses" if value < baseline else "ties"] += 1
    return dict(pairs=paired, actions=uses, versus_restricted=totals)


def run(directory):
    directory.mkdir(parents=True, exist_ok=False)
    with gzip.open(directory / "rows.jsonl.gz", "xt", encoding="utf-8") as stream:
        summary = {n: summarize(stream, n) for n in (2, 3)}
    (directory / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    run(parser.parse_args().directory)
