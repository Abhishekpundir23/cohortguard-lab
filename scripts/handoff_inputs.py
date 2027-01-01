"""Balanced handoff schedules for a single retained development queue."""

from itertools import permutations

from .drain_inputs import compact
from .route_inputs import development

RULES = ("recheck", "cancel", "park")
# Name, barrier, ordered notice IDs and grant names, durable withdrawals.
SCENARIOS = (
    ("clear", "none", (), ()),
    ("writing", "inside", ((1, "VX"),), ("VX",)),
    ("between", "gap", ((1, "VX"),), ("VX",)),
    ("aborted", "gap", ((1, "VX"),), ()),
    ("unrelated", "gap", ((1, "VY"),), ("VY",)),
    ("customer", "gap", ((1, "A"),), ("A",)),
    ("shared", "inside", ((1, "DATA"),), ("DATA",)),
    ("neither", "gap", ((1, "VX"), (2, "DX")), ("VX", "DX")),
    ("duplicate", "gap", ((1, "VX"), (1, "VX")), ("VX",)),
    ("committed", "early", ((1, "VX"),), ("VX",)),
    ("delayed", "late", ((1, "VX"),), ("VX",)),
    ("started", "sent", ((1, "VX"),), ("VX",)),
)


def registry():
    jobs = next(development())
    orders = list(permutations(RULES))
    specs = []
    for repeat in range(6):
        offset = 5 * repeat % len(SCENARIOS)
        for name, phase, notices, changes in SCENARIOS[offset:] + SCENARIOS[:offset]:
            ordinal = next(i for i, item in enumerate(SCENARIOS) if item[0] == name)
            for rule in orders[(ordinal + repeat) % 6]:
                specs.append(dict(case=f"case-{len(specs):03}", jobs=jobs,
                                  scenario=name, phase=phase, notices=[list(n) for n in notices],
                                  changes=list(changes), repeat=repeat, rule=rule))
    return specs


if __name__ == "__main__":
    for row in registry():
        print(compact(row), end="")
