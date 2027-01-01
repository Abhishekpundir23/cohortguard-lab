"""Predeclared calibration and comparison inputs. No evaluation or tuning."""

import argparse
from itertools import islice

from .drain_inputs import compact
from .route_inputs import PRIMARY, STRESS, development

CALIBRATION = (3, 4)
WITNESSES = {0: "VVVVVV", 2: "DVVVVV", 55: "VDVDVV", 57: "VDVVVV", 61: "DVDDVV"}
RULES = ("reactive", "count", "preserve", "seven", "guard", "fixed")
PROBE_BUDGET = 1_000_000


def registry(pilot=False):
    indices = CALIBRATION if pilot else tuple(WITNESSES)
    jobs = list(islice(development(), max(indices) + 1))
    rules = ("views", "split") if pilot else RULES
    histories = ((), ("VX",), ("VY",), ("VX", "VY"), ("VX", "DATA")) if pilot else PRIMARY
    cases = []
    for group, index in enumerate(indices):
        blocks = []
        for rep in range(2 if pilot else 3):
            pos = (group + rep) % len(histories)
            blocks.extend((rep, h) for h in histories[pos:] + histories[:pos])
        if not pilot:
            blocks.extend((0, h) for h in STRESS)
        for block, (rep, changes) in enumerate(blocks):
            offset = (group + block) % len(rules)
            for name in rules[offset:] + rules[:offset]:
                cases.append(dict(case=f"case-{len(cases):03}", jobs=jobs[index], index=index,
                                  block=block, repeat=rep, rule=name, changes=list(changes)))
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true")
    for spec in registry(parser.parse_args().pilot):
        print(compact(spec), end="")
