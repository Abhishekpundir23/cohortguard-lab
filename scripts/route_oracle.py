"""Independent route enumeration and deadline replay, with integer nanoseconds."""

from heapq import heappop, heappush
from itertools import product

_MS = 1_000_000
_TARGETS = "ABCDEF"
_SCENARIOS = ((), ("VX",), ("VY",), ("DX",), ("DY",))


def _replay(jobs, ranked, plan, revoked, edf=False, elapsed=None):
    routes, spare = plan
    prep = 0
    work = {}
    refused = []
    for i in ranked:
        group, size, _ = jobs[i]
        costs = {"V": 30, "D": 30 + 4 * size}
        primary = routes[i]
        alternate = "D" if primary == "V" else "V"
        prep += costs[primary]
        if i == spare:
            prep += costs[alternate]

        active = {r for r in costs if r + group not in revoked}
        if "DATA" in revoked or _TARGETS[i] in revoked or not active:
            refused.append(i)
            continue
        # A missing planned source needs a refusal and rebuild only if there
        # is no independently prepared usable alternative.
        extra = 0 if primary in active or i == spare else 1 + costs[alternate]
        work[i] = (8 + extra) * _MS

    prep *= _MS
    start = prep + 5 * _MS * len(revoked) if elapsed is None else elapsed
    delayed = set()
    if not edf:
        # Maintain a longest-first heap. Remove the higher ID on equal costs.
        accepted = []
        finish = start
        for i, duration in work.items():
            finish += duration
            heappush(accepted, (-duration, -i))
            if finish > jobs[i][2]:
                negative_duration, negative_id = heappop(accepted)
                finish += negative_duration
                delayed.add(-negative_id)

    # Iteration order in work and refused is the original deadline order.
    order = [i for i in work if i not in delayed]
    order.extend(i for i in work if i in delayed)
    now = start
    ontime = 0
    allowed = 0
    for i in order:
        now += work[i]
        allowed |= 1 << i
        if now <= jobs[i][2]:
            ontime |= 1 << i
    return order + refused, ontime, allowed, prep, now + len(refused) * _MS


def _rank(jobs):
    if len(jobs) != 6:
        raise ValueError("expected six reports")
    for group, size, due in jobs:
        if (group not in ("X", "Y") or type(size) is not int or size not in (4, 6, 8)
                or type(due) is not int or due < 0):
            raise ValueError("invalid report")
    return sorted(range(6), key=lambda i: (jobs[i][2], i))


def evaluate(jobs, plan, changes, edf=False, elapsed=None):
    """Return order, timely and authorized masks, modeled prep and final time.

    An observed elapsed time replaces the full modeled pre-service interval.
    """
    routes, spare = plan
    if (not isinstance(routes, str) or len(routes) != 6 or set(routes) - {"D", "V"}
            or type(spare) is not int or not -1 <= spare <= 5):
        raise ValueError("invalid route plan")
    if elapsed is not None and (type(elapsed) is not int or elapsed < 0):
        raise ValueError("invalid elapsed time")
    revoked = set(changes)
    if len(revoked) != len(changes) or revoked - {*_TARGETS, "VX", "VY", "DX", "DY", "DATA"}:
        raise ValueError("invalid changes")
    return _replay(jobs, _rank(jobs), plan, revoked, edf, elapsed)


def choices(jobs):
    """Enumerate every route assignment without consulting the actual changes."""
    ranked = _rank(jobs)
    all_views = ("VVVVVV", -1)

    def forecast(plan):
        # Each scenario occupies a separate six-bit lane. An improvement in
        # another scenario cannot replace a timely report in this one.
        delivered = 0
        for history in _SCENARIOS:
            _, timely, _, prep, _ = _replay(jobs, ranked, plan, history)
            delivered = (delivered << 6) | timely
        return delivered, prep

    required, _ = forecast(all_views)
    scores = []
    for assignment in product("DV", repeat=6):
        for spare in range(-1, 6):
            plan = ("".join(assignment), spare)
            delivered, prep = forecast(plan)
            scores.append((-delivered.bit_count(), prep, plan, delivered))
    best = min(scores)
    protected = min(row for row in scores if row[3] & required == required)
    return {
        "cheap": all_views,
        "reactive": all_views,
        "split": ("DVDVDV", -1),
        "spare": ("VVVVVV", ranked[0]),
        "count": best[2],
        "preserve": protected[2],
    }
