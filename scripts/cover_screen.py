"""Evaluate frozen policies by timely ID, including a hidden service overrun."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from .cover_oracle import simulate
from .cover_policy import decide
from .cover_queues import EVENTS, queues
from .ring_policy import ACTIONS, rotations

PROFILES = ("nominal", "slower")
ROLES = {"gain": ("A", 26), "swap": ("C", 31), "drift": ("B", 37)}


def actual(jobs, profile):
    if profile not in PROFILES:
        raise ValueError("unknown profile")
    return tuple((s, w + int(profile == "slower" and i == 0), d) for i, (s, w, d) in enumerate(jobs))


def mask(rows):
    return sum(1 << i for i, row in enumerate(rows) if row[3])


def evaluate(index, ready):
    choices, predictions, windows = decide(ready)
    scores = {}
    for profile in PROFILES:
        jobs = actual(ready.jobs, profile)
        tables = []
        for h, old in enumerate(rotations(ready.names)):
            table = {}
            for a in ACTIONS:
                table[a] = [mask(simulate(ready.names, old, jobs, ready.focus_deadline, a, event))
                            for event in EVENTS]
                if profile == "nominal" and table[a] != predictions[h][a]:
                    raise ValueError(f"forecast mismatch queue {index} history {h} action {a}")
            tables.append(table)
        scores[profile] = tables
    return dict(index=index, jobs=ready.jobs, focus_deadline=ready.focus_deadline,
                choices=choices, scores=scores), windows


def select(rows):
    """Apply the protocol in role order, keeping the first qualifying event."""
    used, selected = set(), {}
    for role, fallback in ROLES.items():
        profile = "slower" if role == "drift" else "nominal"
        policy = "counts" if role == "swap" else "cover"
        for row in rows:
            if row["index"] in used:
                continue
            for h, table in enumerate(row["scores"][profile]):
                ref = table[row["choices"]["next_use"][h]]
                v = table[row["choices"][policy][h]]
                for i, event in enumerate(EVENTS[1:], 1):
                    if (v[i] & ~ref[i]) if role == "gain" else (ref[i] & ~v[i]):
                        selected[role] = dict(index=row["index"], history=h, change=event, fallback=False)
                        break
                if role in selected:
                    break
            if role in selected:
                break
        if role not in selected:
            index = next(row["index"] for row in rows if row["index"] not in used)
            selected[role] = dict(index=index, history=0, change=fallback, fallback=True)
        used.add(selected[role]["index"])
    return selected


def tally(totals, row):
    choices = row["choices"]
    for profile, tables in row["scores"].items():
        for h, table in enumerate(tables):
            reference = choices["next_use"][h]
            for rule, pair in choices.items():
                counts = totals[profile].setdefault(rule, Counter())
                values = table[pair[h]]
                counts["decisions"] += 1
                counts["changed"] += pair[h] != reference
                losses, gains = 0, 0
                for i, (a, b) in enumerate(zip(values, table[reference], strict=True)):
                    added, lost = (a & ~b).bit_count(), (b & ~a).bit_count()
                    gains += added
                    losses += lost
                    counts["timely"] += a.bit_count()
                    counts["lost_events"] += lost > 0
                    counts["added_events"] += added > 0
                    counts["equal_count_swaps"] += added == lost > 0
                    if i == 0:
                        counts["unchanged_timely"] += a.bit_count()
                        counts["unchanged_lost"] += lost
                        counts["unchanged_added"] += added
                counts["added"] += gains
                counts["lost"] += losses
                counts["decisions_with_loss"] += losses > 0
                counts["strict_opportunities"] += gains > 0 and losses == 0
                if profile == "nominal" and rule in ("cover", "common") and losses:
                    raise ValueError("modeled ID loss")


def run(directory):
    directory.mkdir(parents=True, exist_ok=False)
    rows, windows = [], 0
    totals = {profile: {} for profile in PROFILES}
    with gzip.open(directory / "rows.jsonl.gz", "xt", encoding="utf-8") as stream:
        for i, ready in enumerate(queues()):
            row, n = evaluate(i, ready)
            windows += n
            stream.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
            tally(totals, row)
            rows.append(row)
    summary = dict(queues=len(rows), timelines=len(rows) * 2 * 6, windows=windows,
                   totals=totals, selected=select(rows))
    (directory / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(summary["selected"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    run(parser.parse_args().directory)
