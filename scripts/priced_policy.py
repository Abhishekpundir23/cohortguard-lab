"""Select equivalent inputs using calibrated operation prices, never authority."""

from .route_inputs import PRIMARY
from .route_policy import OTHER, VIEWS, alternatives

SINGLE = tuple(("V" * i + "D" + "V" * (5 - i), -1) for i in range(6))


def build(job, route, prices):
    return prices["V" if route == "V" else f"D{job[1]}"]


def price(jobs, plan, prices):
    routes, spare = plan
    cost = sum(build(job, route, prices) for job, route in zip(jobs, routes, strict=True))
    if spare >= 0:
        cost += build(jobs[spare], OTHER[routes[spare]], prices)
    return cost


def work(jobs, plan, history, prices):
    routes, spare = plan
    pending, terminal, duration = [], [], {}
    for i in sorted(range(6), key=lambda j: jobs[j][2]):
        group, route = jobs[i][0], routes[i]
        lost = route + group in history
        if ("ABCDEF"[i] in history or "DATA" in history
                or (lost and OTHER[route] + group in history)):
            terminal.append(i)
            continue
        pending.append(i)
        duration[i] = prices["store"]
        if lost and spare != i:
            duration[i] += prices["deny"] + build(jobs[i], OTHER[route], prices)
    return pending, terminal, duration


def dispatch(jobs, workload, start):
    """Track the next instant at which any currently true comparison flips."""
    pending, terminal, duration = workload
    keep, now, margin = [], start, None
    for i in pending:
        keep.append(i)
        now += duration[i]
        slack = jobs[i][2] - now
        if slack < 0:
            removed = max(keep, key=lambda k: (duration[k], k))
            now -= duration[removed]
            keep.remove(removed)
        elif margin is None or slack < margin:
            margin = slack

    sequence = keep + [i for i in pending if i not in keep]
    timely, now = 0, start
    for i in sequence:
        now += duration[i]
        slack = jobs[i][2] - now
        if slack >= 0:
            timely |= 1 << i
            if margin is None or slack < margin:
                margin = slack
    # At fixed order comparisons already false remain false as start increases.
    return sequence + terminal, timely, None if margin is None else margin + 1


def path(jobs, plan, history, prices, budget):
    """Yield the left endpoint and timely mask of each reachable interval."""
    start = price(jobs, plan, prices) + len(history) * prices["publish"]
    workload = work(jobs, plan, history, prices)
    t = 0
    while t <= budget:
        _, mask, jump = dispatch(jobs, workload, start + t)
        yield t, mask
        if jump is None:
            break
        t += jump


def forecast(jobs, plan, prices):
    prep = price(jobs, plan, prices)
    return [dispatch(jobs, work(jobs, plan, h, prices), prep + len(h) * prices["publish"])[1]
            for h in PRIMARY]


def floor_gain(jobs, plan, scenarios, budget):
    score = 0
    for prices, history, required in scenarios:
        worst = 6
        for _, actual in path(jobs, plan, history, prices, budget):
            if required & ~actual:
                return None
            worst = min(worst, (actual & ~required).bit_count())
        score += worst
    return score


def choose(jobs, rule, profiles, budget):
    if rule == "reactive":
        return VIEWS
    median = profiles[1]
    if rule == "guard":
        scenarios = [(prices, h, required) for prices in profiles
                     for h, required in zip(PRIMARY, forecast(jobs, VIEWS, prices), strict=True)]
        candidates = []
        for plan in SINGLE:
            gain = floor_gain(jobs, plan, scenarios, budget)
            if gain:
                candidates.append((-gain, price(jobs, plan, median), plan))
        return min(candidates)[2] if candidates else VIEWS
    if rule not in ("seven", "count", "preserve"):
        raise ValueError("unknown rule")
    reference = forecast(jobs, VIEWS, median)
    scores = []
    for plan in ((VIEWS, *SINGLE) if rule == "seven" else alternatives()):
        masks = forecast(jobs, plan, median)
        if rule == "count" or all(not (a & ~b) for a, b in zip(reference, masks, strict=True)):
            scores.append((-sum(m.bit_count() for m in masks), price(jobs, plan, median), plan))
    return min(scores)[2]
