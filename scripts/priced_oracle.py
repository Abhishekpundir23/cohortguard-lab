"""Independent exhaustive replay for the calibrated reporting policies."""

from heapq import heappop, heappush
from itertools import product


_TARGETS = "ABCDEF"
_PRIMARY = ((), ("VX",), ("VY",), ("DX",), ("DY",))
_BASE = ("VVVVVV", -1)
_PRICES = ("V", "D4", "D6", "D8", "deny", "store", "publish")


def _nonnegative(n):
    return type(n) is int and n >= 0


def _rank(jobs, prices):
    if len(jobs) != 6 or any(not _nonnegative(prices.get(k)) for k in _PRICES):
        raise ValueError("invalid jobs or prices")
    for group, size, due in jobs:
        if (group not in ("X", "Y") or type(size) is not int or size not in (4, 6, 8)
                or not _nonnegative(due)):
            raise ValueError("invalid report")
    return sorted(range(6), key=lambda i: (jobs[i][2], i))


def _inputs(jobs, plan, changes, prices):
    routes, spare = plan
    if (type(routes) is not str or len(routes) != 6 or set(routes) - {"D", "V"}
            or type(spare) is not int or not -1 <= spare < 6):
        raise ValueError("invalid route plan")
    revoked = set(changes)
    if len(revoked) != len(changes) or revoked - {*_TARGETS, "DATA", "VX", "VY", "DX", "DY"}:
        raise ValueError("invalid changes")
    return _work(jobs, _rank(jobs, prices), plan, revoked, prices)


def _work(jobs, ranked, plan, revoked, prices):
    """Price the authorized jobs, leaving terminal refusals for the final sweep."""
    routes, spare = plan
    prep = 0
    durations = {}
    refused = []
    for i in ranked:
        group, size, _ = jobs[i]
        detail, view = prices[f"D{size}"], prices["V"]
        main, other = (detail, view) if routes[i] == "D" else (view, detail)
        prep += main + (other if spare == i else 0)
        if ("DATA" in revoked or _TARGETS[i] in revoked
                or ("V" + group in revoked and "D" + group in revoked)):
            refused.append(i)
            continue
        durations[i] = prices["store"]
        if routes[i] + group in revoked and i != spare:
            durations[i] += prices["deny"] + other
    start = prep + len(revoked) * prices["publish"]
    return prep, start, durations, refused


def _schedule(jobs, durations, start):
    # durations has deadline order, with index as the secondary key.
    deferred = set()
    heap = []
    end = start
    for i, duration in durations.items():
        heappush(heap, (-duration, -i))
        end += duration
        if end > jobs[i][2]:
            negative_cost, negative_id = heappop(heap)
            end += negative_cost
            deferred.add(-negative_id)
    order = [i for i in durations if i not in deferred]
    order.extend(i for i in durations if i in deferred)
    timely = 0
    now = start
    for i in order:
        now += durations[i]
        if now <= jobs[i][2]:
            timely |= 1 << i
    return order, timely, now


def evaluate(jobs, plan, changes, prices, elapsed=None):
    """Use elapsed as the entire pre-service duration when measured."""
    prep, start, durations, refused = _inputs(jobs, plan, changes, prices)
    if elapsed is not None:
        if not _nonnegative(elapsed):
            raise ValueError("invalid elapsed time")
        start = elapsed
    order, timely, now = _schedule(jobs, durations, start)
    allowed = sum(1 << i for i in durations)
    return order + refused, timely, allowed, prep, now + len(refused) * prices["deny"]


def points(jobs, plan, changes, prices, budget):
    """Return masks at zero and every possible integer change through budget.

    Both prefix admission and final completion compare a deadline against
    start + planning time + the cost of a nonempty subset of active jobs.
    Equality is timely. Enumerating every subset includes some unreachable
    comparisons, but misses no transition when the dispatch order changes.
    """
    if not _nonnegative(budget):
        raise ValueError("invalid planning budget")
    _, start, durations, _ = _inputs(jobs, plan, changes, prices)
    sums = set()
    for duration in durations.values():
        sums |= {duration + total for total in sums}
        sums.add(duration)
    ticks = {0}
    for i in durations:
        for cost in sums:
            tick = jobs[i][2] - start - cost + 1
            if 0 < tick <= budget:
                ticks.add(tick)
    return {t: _schedule(jobs, durations, start + t)[1] for t in sorted(ticks)}


def choices(jobs, profiles, budget):
    """Select plans using just the three calibration profiles and job descriptions."""
    if len(profiles) != 3 or not _nonnegative(budget):
        raise ValueError("expected three price profiles and a planning budget")
    median = profiles[1]
    ranked = _rank(jobs, median)
    scenarios = [(prices, history, evaluate(jobs, _BASE, history, prices)[1])
                 for prices in profiles for history in _PRIMARY]
    reference = [evaluate(jobs, _BASE, history, median)[1] for history in _PRIMARY]
    all_scores, protected, seven, safe = [], [], [], []
    for assignment in product("DV", repeat=6):
        routes = "".join(assignment)
        for spare in range(-1, 6):
            plan = routes, spare
            masks = []
            for history in _PRIMARY:
                prep, start, durations, _ = _work(jobs, ranked, plan, history, median)
                masks.append(_schedule(jobs, durations, start)[1])
            score = -sum(mask.bit_count() for mask in masks), prep, plan
            all_scores.append(score)
            if any(required & ~mask for required, mask in zip(reference, masks, strict=True)):
                continue
            protected.append(score)
            if spare != -1 or routes.count("D") > 1:
                continue
            seven.append(score)
            if plan == _BASE:
                continue

            # Median protection at zero is necessary, but insufficient, for
            # protection at every planning time under all price profiles.
            gain = 0
            for prices, history, required in scenarios:
                masks_by_time = points(jobs, plan, history, prices, budget)
                if any(required & ~mask for mask in masks_by_time.values()):
                    break
                gain += min((mask & ~required).bit_count() for mask in masks_by_time.values())
            else:
                if gain:
                    safe.append((-gain, prep, plan))
    return {"reactive": _BASE, "count": min(all_scores)[2], "preserve": min(protected)[2],
            "seven": min(seven)[2], "guard": min(safe)[2] if safe else _BASE}
