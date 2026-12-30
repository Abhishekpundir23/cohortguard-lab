"""Frozen development inputs for single-copy preparation."""

from itertools import islice
import json

from .drain_inputs import TARGETS, bursts, compact

PROFILES = ("incidental", "required")
WINDOWS = (100, 160, 225)  # ms
PRIMARY = ("", "X", "Y", "XY")
STRESS = tuple(a + t for a in "XY" for t in TARGETS)
AUX_NS = 65_000_000
PUBLISH_NS = 4_019_333
RULES = ("isolated", "reactive", "earliest", "longest", "last_start", "paired", "alphabetic")
BLOCKS = (
    (0, "incidental", 225, ""),
    (0, "incidental", 225, "XC"),
    (1, "incidental", 100, "XY"),
    (2, "required", 225, "XY"),
    (3, "required", 160, ""),
    (4, "incidental", 160, "X"),
    (5, "required", 160, "Y"),
    (8, "incidental", 225, "YB"),
)


def development():
    return islice(bursts(), 1024)


def registry():
    jobs = list(islice(development(), max(b[0] for b in BLOCKS) + 1))
    cases = []
    for group, (index, profile, window, changes) in enumerate(BLOCKS):
        offset = group % len(RULES)
        for rule in RULES[offset:] + RULES[:offset]:
            cases.append(dict(case=f"case-{len(cases):03}", index=index, jobs=jobs[index],
                              profile=profile, window=window, changes=changes, rule=rule))
    return json.loads(json.dumps(cases))


if __name__ == "__main__":
    for item in registry():
        print(compact(item), end="")
