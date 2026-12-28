"""Post-hoc check of frozen placements under all ways to add two passes."""

import argparse
from collections import Counter
import gzip
from itertools import combinations_with_replacement
import json
from pathlib import Path

from .budget_queues import queues
from .budget_screen import compact
from .cover_oracle import simulate
from .cover_policy import forecast
from .cover_queues import EVENTS
from .cover_screen import mask
from .ring_policy import Ready, rotations


def inspect(ready, decision, stream, totals):
    """Only differing actions need simulation for a paired difference."""
    choices = decision["choices"]
    for h, old in enumerate(rotations(ready.names)):
        reference = choices["next_use"][h]
        alternatives = {k: choices[k][h] for k in ("budget", "cover")
                        if choices[k][h] != reference}
        if not alternatives:
            continue
        for i, j in combinations_with_replacement(range(6), 2):
            jobs = tuple((s, work + (p == i) + (p == j), due)
                         for p, (s, work, due) in enumerate(ready.jobs))
            scores = {}
            variant = Ready(ready.names, jobs, ready.focus_deadline)
            for action in sorted({reference, *alternatives.values()}):
                scores[action] = [mask(simulate(ready.names, old, jobs, ready.focus_deadline, action, event))
                                  for event in EVENTS]
                if scores[action] != forecast(variant, old, action)[0]:
                    raise ValueError("extra-pass forecast mismatch")
            stream.write(compact(dict(index=decision["index"], history=h, extra=[i, j], scores=scores)))
            for rule, action in alternatives.items():
                cell = totals[rule][f"{i},{j}"]
                for k, (a, b) in enumerate(zip(scores[action], scores[reference], strict=True)):
                    cell.update(added=(a & ~b).bit_count(), lost=(b & ~a).bit_count())
                    if b & ~a and "first_loss" not in cell:
                        cell["first_loss"] = dict(index=decision["index"], history=h, event=EVENTS[k],
                                                  missing=b & ~a, action=action, reference=reference)


def run(decisions, directory):
    directory.mkdir(parents=True, exist_ok=False)
    totals = {rule: {f"{i},{j}": Counter() for i, j in combinations_with_replacement(range(6), 2)}
              for rule in ("budget", "cover")}
    with decisions.open() as file, gzip.open(directory / "pairs.jsonl.gz", "xt", encoding="utf-8") as stream:
        for index, (ready, line) in enumerate(zip(queues(), file, strict=True)):
            row = json.loads(line)
            if row["index"] != index:
                raise ValueError("wrong decision order")
            inspect(ready, row, stream, totals)
    (directory / "pairs.json").write_text(json.dumps(totals, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("decisions", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    run(args.decisions, args.directory)
