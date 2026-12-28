"""Fixed service orders for the component calibration pilot."""

import json

from .drain_inputs import EVENTS, compact
from .margin_inputs import grid

RULES = ("margin", "priced", "first", "anchor", "moore")
BLOCKS = (("unchanged", 8, 0), ("auxiliary", 6, 3), ("double", 7, 6), ("target", 17, 14))


def registry():
    """Rotate scenarios and give every policy every position in each scenario."""
    jobs = list(grid())
    cases = []

    def block(family, index, event, repeat, offset):
        for position, rule in enumerate(RULES[offset:] + RULES[:offset]):
            cases.append(dict(case=f"case-{len(cases):03}", family=family, index=index,
                              jobs=jobs[index], changes=EVENTS[event], profile="plan", rule=rule,
                              repeat=repeat, position=position, warmup=repeat == -1))

    block("warmup", 0, 1, -1, 0)
    for repeat in range(len(RULES)):
        for pos in range(len(BLOCKS)):
            group = (repeat + pos) % len(BLOCKS)
            block(*BLOCKS[group], repeat, (repeat + 2 * group) % len(RULES))
    return json.loads(json.dumps(cases))


if __name__ == "__main__":
    for item in registry():
        print(compact(item), end="")
