"""Freeze worker choices before evaluating all service and event combinations."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from .budget_policy import decide, project
from .budget_queues import INSIDE, OUTSIDE, queues, scenario
from .cover_oracle import simulate
from .cover_queues import EVENTS
from .cover_screen import mask
from .ring_policy import rotations

FALLBACK = {"gain": ("q0", ("A", 26)), "rescue": ("q1", ("C", 31)), "outside": ("ends", ("B", 34))}


def compact(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n"


def freeze(directory):
    directory.mkdir(parents=True, exist_ok=False)
    with (directory / "decisions.jsonl").open("x") as file:
        for i, ready in enumerate(queues()):
            file.write(compact(decide(i, ready)))


def evaluate(ready, decision):
    scores = {}
    for p in (*INSIDE, *OUTSIDE, "margin"):
        variant = scenario(ready, p)
        pair = []
        for old in rotations(ready.names):
            table = {}
            for action, (forecast, _) in project(ready, p, old).items():
                values = [mask(simulate(ready.names, old, variant.jobs, variant.focus_deadline, action, e))
                          for e in EVENTS]
                if values != forecast:
                    raise ValueError(f"forecast mismatch {decision['index']} {p} {old} {action}")
                table[action] = values
            pair.append(table)
        scores[p] = pair
    return dict(decision, jobs=ready.jobs, focus_deadline=ready.focus_deadline, scores=scores)


def qualify(row, role):
    choices = row["choices"]
    for h in range(2):
        for p in (OUTSIDE if role == "outside" else INSIDE[1:]):
            table = row["scores"][p][h]
            baseline = table[choices["next_use"][h]]
            budget = table[choices["budget"][h]]
            cover = table[choices["cover"][h]]
            for i, event in enumerate(EVENTS[1:], 1):
                loss = baseline[i] & ~budget[i]
                if ((role == "gain" and budget[i] & ~baseline[i])
                        or (role == "rescue" and baseline[i] & ~cover[i] and not loss)
                        or (role == "outside" and loss)):
                    return dict(index=row["index"], history=h, profile=p, change=event, fallback=False)


def select(matches):
    used, selected = set(), {}
    for role, (profile, event) in FALLBACK.items():
        first = next(i for i in range(len(FALLBACK)) if i not in used)
        fallback = dict(index=first, history=0, profile=profile, change=event, fallback=True)
        selected[role] = next((r for r in matches[role] if r["index"] not in used), fallback)
        used.add(selected[role]["index"])
    return selected


def tally(row, totals, cost):
    choices = row["choices"]
    for h in range(2):
        work = row["work"][h]
        cost["decisions"] += 1
        cost.update(work)
        cost["changed"] += choices["budget"][h] != choices["next_use"][h]
        cost["stopped_after_nominal"] += work["forecasts"] == 6
        cost["changed_from_cover"] += choices["budget"][h] != choices["cover"][h]
        cost["different_count_choice"] += choices["budget"][h] != choices["counts"][h]
        cost["different_slack_choice"] += choices["budget"][h] != choices["slack"][h]
        for rejection in row["rejections"][h].values():
            cost["rejected_" + rejection[0]] += 1
        for profile in (*INSIDE, *OUTSIDE):
            table = row["scores"][profile][h]
            ref = table[choices["next_use"][h]]
            for name, actions in choices.items():
                counts = totals[profile].setdefault(name, Counter())
                values = table[actions[h]]
                gains, losses = 0, 0
                for i, (a, b) in enumerate(zip(values, ref, strict=True)):
                    added, lost = (a & ~b).bit_count(), (b & ~a).bit_count()
                    gains += added
                    losses += lost
                    counts["timely"] += a.bit_count()
                    counts["loss_events"] += lost > 0
                    counts["equal_count_swaps"] += added == lost > 0
                    if not i:
                        counts["unchanged_added"] += added
                        counts["unchanged_lost"] += lost
                        counts["unchanged_timely"] += a.bit_count()
                counts.update(added=gains, lost=losses)
                if profile in INSIDE and name in ("budget", "common") and losses:
                    raise ValueError("modeled reference ID lost")


def score(directory):
    totals = {p: {} for p in (*INSIDE, *OUTSIDE)}
    cost = Counter()
    matches = {k: [] for k in FALLBACK}
    with (directory / "decisions.jsonl").open() as recorded, gzip.open(
            directory / "rows.jsonl.gz", "xt", encoding="utf-8", compresslevel=6) as stream:
        for i, (ready, line) in enumerate(zip(queues(), recorded, strict=True)):
            decision = json.loads(line)
            if decision["index"] != i:
                raise ValueError("wrong decision order")
            row = evaluate(ready, decision)
            stream.write(compact(row))
            tally(row, totals, cost)
            # At most two earlier selections can disqualify a queue.
            for role in matches:
                if len(matches[role]) < len(FALLBACK) and (candidate := qualify(row, role)):
                    matches[role].append(candidate)
    result = dict(selected=select(matches), work=cost, totals=totals)
    (directory / "summary.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(result["selected"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("freeze", "score"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    (freeze if args.phase == "freeze" else score)(args.directory)
