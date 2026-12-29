"""Matched development cases for the report-store writer experiment."""

from itertools import islice
import json

from .drain_inputs import bursts, compact
from .live_inputs import HISTORIES, INDICES


MODES = ("native", "fifo")
REPEATS = 6


def registry():
    jobs = list(islice(bursts(), max(INDICES) + 1))
    cases = []

    def pair(group, repeat):
        index = INDICES[group]
        order = MODES if (max(0, repeat) + group) % 2 == 0 else MODES[::-1]
        for position, mode in enumerate(order):
            cases.append(dict(case=f"case-{len(cases):03}", index=index, jobs=jobs[index],
                              changes=HISTORIES[group % 4], repeat=repeat, warmup=repeat == -1,
                              position=position, rule="priced", mode=mode))

    pair(0, -1)
    for repeat in range(REPEATS):
        for pos in range(len(INDICES)):
            pair((pos + repeat) % len(INDICES), repeat)
    return json.loads(json.dumps(cases))


if __name__ == "__main__":
    for spec in registry():
        print(compact(spec), end="")
