"""Relative schedules for one publisher and an independent service lane."""

from .drain_inputs import compact
from .route_inputs import development

RULES = ("wait", "cancel", "eager", "slack", "guard")
DELAYS_MS = dict(short=12, middle=70, long=152, abort=140, customer=162,
                 unrelated=15, delayed=12)
INDICES = (0, 6)
REPEATS = 5


def registry():
    queues = list(development())
    episodes = [(i, scenario) for scenario in DELAYS_MS for i in INDICES]
    cases = []
    for repeat in range(REPEATS):
        offset = (3 * repeat) % len(episodes)
        for position in range(len(episodes)):
            j = (offset + position) % len(episodes)
            index, scenario = episodes[j]
            jobs = queues[index]
            group = jobs[0][0]
            notice = {"customer": "A", "unrelated": "D" + group}.get(scenario, "V" + group)
            changes = [] if scenario == "abort" else [notice]
            shift = (repeat + j) % len(RULES)
            for rule in RULES[shift:] + RULES[:shift]:
                cases.append(dict(case=f"case-{len(cases):03}", index=index, scenario=scenario,
                                  repeat=repeat, rule=rule, jobs=jobs, notice=notice,
                                  changes=changes, delay_ns=DELAYS_MS[scenario] * 1_000_000))
    return cases


if __name__ == "__main__":
    for spec in registry():
        print(compact(spec), end="")
