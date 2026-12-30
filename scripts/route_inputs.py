"""Frozen development rows and serial release histories for equivalent recipes."""

from itertools import islice

from .drain_inputs import bursts, compact

RULES = ("cheap", "reactive", "split", "spare", "count", "preserve")
PRIMARY = ((), ("VX",), ("VY",), ("DX",), ("DY",))
STRESS = (("VX", "VY"), ("VX", "DX"), ("VX", "A"), ("DATA",), ("VX", "DATA"))
GRANTS = (*"ABCDEF", "DATA", "VX", "VY", "DX", "DY")


def development():
    for jobs in islice(bursts(), 128):
        remaining = iter("XY")
        yield [[aux or next(remaining), 2 + 2 * passes, (180 + 8 * label) * 1_000_000]
               for aux, passes, _, label in jobs]


def registry():
    queues = list(islice(development(), 2))
    histories = [(), PRIMARY[1], STRESS[0], (), PRIMARY[2], STRESS[1], (),
                 PRIMARY[3], STRESS[2], (), PRIMARY[4], STRESS[3], STRESS[4], ()]
    cases = []
    for j, history in enumerate(histories):
        for k in range(2):
            index = (j + k) % 2
            offset = (j + 3 * index) % len(RULES)
            for rule in RULES[offset:] + RULES[:offset]:
                cases.append(dict(case=f"case-{len(cases):03}", index=index, rule=rule,
                                  block=j, changes=list(history), jobs=queues[index]))
    return cases


if __name__ == "__main__":
    for spec in registry():
        print(compact(spec), end="")
