"""Frozen inputs for the serialized store experiment. No policy code."""

import json
from random import Random

TARGETS = "ABCDEF"
SOURCES = TARGETS + "XY"
RULES = ("immediate", "drain", "fifo", "edf", "shortest", "head", "blind", "guard", "moore", "anchor")
EVENTS = ((), (("X", 1),), (("Y", 1),), (("X", 5),), (("Y", 5),),
          (("X", 1), ("Y", 8)), (("Y", 1), ("X", 8))) + tuple(
    ((aux, 1), (source, 8)) for aux in "XY" for source in TARGETS
)


def bursts():
    rng = Random(2026122811)
    seen = set()
    while len(seen) < 1152:
        labels = [None, None, "X", "X", "Y", "Y"]
        rng.shuffle(labels)
        jobs = tuple((aux, rng.randint(1, 3), rng.randint(1, 4), rng.randint(4, 24))
                     for aux in labels)
        if jobs not in seen:
            seen.add(jobs)
            yield jobs


def compact(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"


def inputs():
    for i, jobs in enumerate(bursts()):
        yield dict(index=i, jobs=jobs, split="screen" if i < 1024 else "reserved")


if __name__ == "__main__":
    for record in inputs():
        print(compact(record), end="")
