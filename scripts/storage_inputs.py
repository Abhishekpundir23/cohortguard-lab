"""Crossover of two ledger locations under the same Park handoff rule."""

from itertools import permutations

from .drain_inputs import compact
from .handoff_inputs import registry as handoffs

HISTORIES = ("clear", "writing", "shared")
STORES = ("bind", "volume")
REPEATS = 24


def registry():
    sources = {s["scenario"]: s for s in handoffs() if s["rule"] == "park" and s["repeat"] == 0}
    orders = list(permutations(HISTORIES))
    cases = []
    for repeat in range(REPEATS):
        for position, name in enumerate(orders[repeat % len(orders)]):
            reverse = (repeat + repeat // len(orders) + position) % 2
            for storage in (STORES[::-1] if reverse else STORES):
                cases.append(dict(sources[name], repeat=repeat, storage=storage,
                                  case=f"case-{len(cases):03}"))
    return cases


if __name__ == "__main__":
    for spec in registry():
        print(compact(spec), end="")
