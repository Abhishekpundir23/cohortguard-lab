"""Frozen synthetic inputs for the report-by-report preservation comparison."""

import json
from random import Random

from .ring_policy import Ready


NAMES = tuple("ABEC")
EVENTS = (None,) + tuple((source, tick) for tick in range(25, 46) for source in NAMES)


def queues():
    rng = Random(20261228)
    for length in (5, 6):
        seen = set()
        while len(seen) < 512:
            order = rng.choices(NAMES[:3], k=length)
            passes = rng.choices((1, 2, 3), k=length)
            focus = rng.choice((27, 28, 30, 31))
            deadlines = sorted(rng.choices(range(31, 48), k=length))
            if len(set(order)) != 3 or len(set(passes)) == 1:
                continue
            ready = Ready(NAMES, tuple(zip(order, passes, deadlines)), focus)
            if ready not in seen:
                seen.add(ready)
                yield ready


if __name__ == "__main__":
    for i, ready in enumerate(queues()):
        print(json.dumps(dict(index=i, jobs=ready.jobs, focus_deadline=ready.focus_deadline),
                         sort_keys=True, separators=(",", ":")))
