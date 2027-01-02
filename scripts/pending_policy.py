"""Choose disjoint work while the broker waits for one permission decision.

This fixed-price scheduler has no access to notices, data or the ledger.
Its output only orders attempts. The store checks every operation.
"""

from cohortguard.deadline import check
from .pending_inputs import RULES

MS = 1_000_000
OPEN = 10 * MS
DISPATCH = MS
RETIRE = 5 * MS


def route_for(jobs, i):
    return "V" if jobs[i][0] == jobs[0][0] else "D"


def edf(jobs):
    return sorted(range(1, 6), key=lambda i: (jobs[i][2], i))


def affected(jobs, i, notice):
    return notice in ("ABCDEF"[i], "DATA", route_for(jobs, i) + jobs[i][0])


def cost(jobs, i, route):
    return (27 + (2 * jobs[i][1] if route == "D" else 0)) * MS


def suffix(jobs, notice, withdrawn, canceled=False):
    """(Customer, duration, has reply) after visibility, before skipping early work."""
    if withdrawn and notice == "A":
        yield 0, 0 if canceled else RETIRE, False
    elif withdrawn:
        yield 0, cost(jobs, 0, "D") + (0 if canceled else RETIRE), True
    else:
        yield 0, cost(jobs, 0, "V") if canceled else 17 * MS, True
    for i in edf(jobs):
        retry = withdrawn and affected(jobs, i, notice)
        yield i, 10 * MS + cost(jobs, i, "D") if retry else cost(jobs, i, route_for(jobs, i)), True


def _preserves(jobs, scenarios, done, start, end):
    # In (start, end] every candidate finish is fixed. The wait schedule
    # moves only later, so test its largest timely set at start + 1 ns.
    # Every job in done finishes by end, before its waiting counterpart.
    for scenario in scenarios:
        waiting, filled = OPEN + start + 1, OPEN + end
        for i, duration, reply in scenario:
            waiting += duration
            if i in done:
                continue
            filled += duration
            if reply and waiting <= jobs[i][2] < filled:
                return False
    return True


def _guard(jobs, eligible, durations, scenarios):
    # A set fixes the clock and residual queue. Among safe paths to it,
    # retain the earliest EDF rank sequence. Later transitions are identical.
    level = {frozenset(): (DISPATCH, ())}
    while True:
        following = {}
        for done, (start, order) in level.items():
            for rank, i in enumerate(eligible):
                if i in done:
                    continue
                larger = done | {i}
                path = order + (rank,)
                if larger in following and following[larger][1] <= path:
                    continue
                end = start + durations[i]
                if _preserves(jobs, scenarios, larger, start, end):
                    following[larger] = end, path
        if not following:
            _, best = min(level.values(), key=lambda x: (-x[0], x[1]))
            return [eligible[r] for r in best]
        level = following


def plan(jobs, notice, rule):
    check(len(jobs) == 6 and notice in ("A", "V" + jobs[0][0]) and rule in RULES,
          "unexpected pending request")
    if rule == "wait":
        return []
    eligible = [i for i in edf(jobs) if not affected(jobs, i, notice)]
    if rule in ("cancel", "eager"):
        return eligible
    durations = {i: cost(jobs, i, route_for(jobs, i)) for i in eligible}
    scenarios = [list(suffix(jobs, notice, outcome)) for outcome in (False, True)]
    if rule == "slack":
        left = jobs[0][2] - OPEN - DISPATCH - max(s[0][1] for s in scenarios if s[0][2])
        for n, i in enumerate(eligible):
            left -= durations[i]
            if left < 0:
                return eligible[:n]
        return eligible
    return _guard(jobs, eligible, durations, scenarios)
