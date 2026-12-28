"""Inputs for the bounded service uncertainty experiment. No placement outcomes."""

import json
from random import Random

from .cover_queues import NAMES
from .ring_policy import Ready


INSIDE = ("nominal", "q0", "q1", "q2", "q3", "q4", "q5")
OUTSIDE = ("ends", "middle")


def queues():
    rng = Random(2026122810)
    seen = set()
    while len(seen) < 1024:
        order = rng.choices(NAMES[:3], k=6)
        passes = rng.choices((1, 2, 3), k=6)
        focus = rng.choice((27, 28, 30, 31))
        due = sorted(rng.choices(range(31, 46), k=6))
        if len(set(order)) != 3 or len(set(passes)) == 1:
            continue
        ready = Ready(NAMES, tuple(zip(order, passes, due)), focus)
        if ready not in seen:
            seen.add(ready)
            yield ready


def scenario(ready, profile):
    if len(ready.jobs) != 6 or profile not in (*INSIDE, *OUTSIDE, "margin"):
        raise ValueError("invalid service profile or queue")
    extra = [0] * 6
    if profile in INSIDE[1:]:
        extra[int(profile[1])] = 1
    elif profile == "ends":
        extra[0] = extra[5] = 1
    elif profile == "middle":
        extra[3] = 2
    margin = int(profile == "margin")
    jobs = tuple((s, passes + extra[i], due - margin) for i, (s, passes, due) in enumerate(ready.jobs))
    return Ready(ready.names, jobs, ready.focus_deadline - margin)


if __name__ == "__main__":
    for i, ready in enumerate(queues()):
        print(json.dumps(dict(index=i, jobs=ready.jobs, focus_deadline=ready.focus_deadline),
                         sort_keys=True, separators=(",", ":")))
