"""Exercise all six placements on the selected queues in the existing SQLite service."""

import argparse
import json
from pathlib import Path

from cohortguard.deadline import check
from cohortguard.resources import snapshot, summarize
from .cover_queues import NAMES, queues
from .cover_screen import PROFILES, actual
from .ring_fixture import execute, save
from .ring_policy import ACTIONS, rotations


# The standalone recount verifies these against the full score file. No
# qualifying count-only loss was found. "swap" is the predeclared fallback.
SELECTED = {"gain": (63, ("B", 25)), "swap": (0, ("C", 31)), "drift": (80, ("C", 34))}


def registry():
    inputs = list(queues())
    cases = []
    for role, (index, event) in SELECTED.items():
        ready = inputs[index]
        for profile in PROFILES:
            jobs = actual(ready.jobs, profile)
            for old in rotations(NAMES):
                for change in (None, event):
                    for action in ACTIONS:
                        cases.append(dict(case=f"case-{len(cases):03}", family=role, index=index,
                                          names=NAMES, profile=profile, old=old, jobs=jobs,
                                          focus_deadline=ready.focus_deadline, action=action, change=change))
    return json.loads(json.dumps(cases))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    directory = parser.parse_args().directory
    directory.mkdir(parents=True, exist_ok=False)
    cases = registry()
    save(directory / "manifest.json", dict(cases=cases, state_kib=4096))
    before = snapshot()
    try:
        check((before["cpu.max"], before["memory.max"], before["pids.max"]) ==
              ("100000 100000", 268435456, 64), "wrong container limits")
        for spec in cases:
            execute(directory / spec["case"], spec, 4096)
            print(spec["case"], flush=True)
    finally:
        after = snapshot()
        save(directory / "resources.json", dict(before=before, after=after,
                                                summary=summarize(before, after)))


if __name__ == "__main__":
    main()
