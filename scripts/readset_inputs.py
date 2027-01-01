"""Frozen, paired development blocks for read observation only."""

import argparse
from itertools import islice

from .drain_inputs import compact
from .route_inputs import development

INDICES = (0, 2, 55, 61)
PRIMARY = ((), ("VX",), ("VY",), ("VX", "VY"))
STRESS = (("VX", "A"), ("VX", "DX"), ("DATA",), ("VX", "DATA"))
RULES = ("serial", "atomic")
SOURCES = ("A", "DATA", "VX")
PHASES = ("before", "first", "second", "observed", "captured")


def registry():
    jobs = list(islice(development(), max(INDICES) + 1))
    cases = []
    for pos, index in enumerate(INDICES):
        for repeat in range(8):
            histories = PRIMARY if repeat < 6 else STRESS
            offset = (pos + repeat) % 4
            for j, history in enumerate(histories[offset:] + histories[:offset]):
                block = 4 * repeat + j
                first = (repeat + pos + histories.index(history)) % 2
                for rule in RULES[first:] + RULES[:first]:
                    cases.append(dict(case=f"case-{len(cases):03}", index=index, block=block,
                                      repeat=repeat if repeat < 6 else repeat - 6,
                                      jobs=jobs[index], changes=list(history), rule=rule))
    return cases


def boundaries():
    return [dict(case=f"{rule}-{phase}-{source}", rule=rule, phase=phase, source=source)
            for rule in RULES for phase in PHASES for source in SOURCES]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boundaries", action="store_true")
    for spec in boundaries() if parser.parse_args().boundaries else registry():
        print(compact(spec), end="")
