"""Frozen development bursts and calibrated integer nanoseconds."""

from itertools import islice
import json

from .drain_inputs import bursts, compact


# Rounded-up median and nearest-rank p90 less that median from the pilot.
INIT, INIT_EXTRA = 7917, 2292
CHOOSE, CHOOSE_EXTRA = 5000, 3375
COMMIT, COMMIT_EXTRA = 6568334, 560416
REFUSAL, REFUSAL_EXTRA = 378750, 93125
RECORD, RECORD_EXTRA = 458, 167
REGEN = {1: 85026667, 2: 149408167, 3: 214803500}
REGEN_EXTRA = {1: 1946042, 2: 2259166, 3: 9718375}

RULES = ("reserve", "priced", "first", "anchor", "moore")
INDICES = (0, 1, 2, 3, 4, 5, 9, 10)
HISTORIES = ((), (("X", 12000000),), (("Y", 3000000), ("X", 24000000)),
             (("Y", 3000000), ("B", 24000000)))


def registry():
    jobs = list(islice(bursts(), max(INDICES) + 1))
    cases = []

    def block(group, repeat):
        index = INDICES[group]
        offset = (max(0, repeat) + 2 * group) % len(RULES)
        for position, rule in enumerate(RULES[offset:] + RULES[:offset]):
            cases.append(dict(case=f"case-{len(cases):03}", index=index, jobs=jobs[index],
                              changes=HISTORIES[group % 4], repeat=repeat, warmup=repeat == -1,
                              position=position, rule=rule))

    block(0, -1)
    for repeat in range(5):
        for pos in range(len(INDICES)):
            block((pos + repeat) % len(INDICES), repeat)
    return json.loads(json.dumps(cases))


if __name__ == "__main__":
    for item in registry():
        print(compact(item), end="")
