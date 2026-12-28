"""Replay charged dispatches independently in quarter ticks.

The dispatcher sees only paid time and observed withdrawals. The separate
offline calculation sees the complete history and actual service times.
"""

_TARGETS = "ABCDEF"
_RULES = ("drain", "guard", "moore", "anchor", "first", "priced", "flat", "margin")
_PROFILES = ("exact", "plan") + tuple(f"{kind}{i}" for kind in "sr" for i in range(6))


def _prepare(jobs, changes, profile):
    if len(jobs) != 6 or profile not in _PROFILES:
        raise ValueError("expected six reports and a supported profile")
    times, deadlines = [], []
    for aux, passes, cost, due in jobs:
        if (aux not in ("X", "Y", None) or type(due) is not int
                or type(cost) is not int or cost <= 0 or type(passes) is not int or passes <= 0):
            raise ValueError("invalid report")
        times.append((4 * cost, 4 * (3 + passes + cost)))
        deadlines.append(4 * due)
    at = {}
    for source, tick in changes:
        if source not in "ABCDEFXY" or len(source) != 1 or type(tick) is not int or tick < 0:
            raise ValueError("invalid withdrawal")
        at[source] = min(at.get(source, 4 * tick), 4 * tick)

    # Sort once. A retry has the same deadline and index as its original.
    order = sorted(range(6), key=deadlines.__getitem__)
    finish, promised = 0, set()
    for i in order:
        finish += times[i][0]
        if finish <= deadlines[i]:
            promised.add(i)
    fee = int(profile != "exact")
    overrun = None if profile in ("exact", "plan") else (int(profile[1]), int(profile[0] == "r"))
    return order, times, deadlines, promised, at, fee, overrun


def _scan(indices, start, costs, deadlines, mandatory=()):
    """Keep EDF insertion order, recomputing prefix cost after each removal."""
    kept = {}
    for i in indices:
        kept[i] = costs[i]
        while kept and start + sum(kept.values()) > deadlines[i]:
            victim = max((j for j in kept if j not in mandatory),
                         key=lambda j: (kept[j], j), default=None)
            if victim is None:
                return None
            del kept[victim]
    return kept


def _dispatch(rule, pending, now, stale, times, due, promised, fee, paid):
    first = next(iter(pending))
    if rule in ("drain", "guard"):
        originals = [i for i in pending if not pending[i]]
        if not originals:
            return first
        retry = next((i for i in pending if pending[i]), None)
        if rule == "drain" or retry is None:
            return originals[0]

        def timely(clock):
            result = set()
            for i in originals:
                clock += times[i][0]
                if clock <= due[i] and i not in stale:
                    result.add(i)
            return result

        return originals[0] if timely(now) - timely(now + times[retry][1]) else retry

    live = [i for i in pending if i in promised and not pending[i] and i not in stale]
    if rule == "first" and live:
        return live[0]

    charged = rule in ("priced", "flat", "margin")
    p = fee if charged else 0
    start = now - p
    costs = {i: times[i][attempt] + p + (times[i][1] + p if i in stale else 0)
             for i, attempt in pending.items()}
    if not charged:
        keep = _scan(pending, start, costs, due, live if rule == "anchor" else ())
        if keep is None:
            # An overloaded promise-only prefix has no removable job.
            return live[0]
        return next(iter(keep), first)

    if rule == "flat" and not paid:
        start += 4
    required = _scan(live, start, costs, due)
    if rule == "margin" and not paid:
        due = due.copy()
        finish = start
        for i in required:
            finish += costs[i]
            due[i] = max(finish, due[i] - 4)
    keep = _scan(pending, start, costs, due, required)
    if keep is None:
        raise ValueError("second scan lost a feasible commitment")
    return next(iter(keep), first)


def simulate(jobs, changes, profile, rule):
    """Derive every action and acknowledgment from unscaled input tuples."""
    if rule not in _RULES:
        raise ValueError("invalid scheduling rule")
    order, times, due, promised, at, fee, overrun = _prepare(jobs, changes, profile)
    pending = dict.fromkeys(order, 0)
    actions, ack = [], [None] * 6
    paid, end = False, 0
    while pending:
        start = end + fee
        withdrawn = {s for s in at if at[s] <= start}
        for i in tuple(pending):
            if _TARGETS[i] in withdrawn:
                del pending[i]
        if not pending:
            break
        stale = {i for i in pending if not pending[i] and jobs[i][0] in withdrawn}
        i = _dispatch(rule, pending, start, stale, times, due, promised, fee, paid)
        retry = pending[i]
        end = start + times[i][retry]
        if (i, retry) == overrun:
            end += 4
            paid = True

        # A target withdrawal wins a tie with commit. An auxiliary withdrawal
        # can force a clean retry but never invalidates that retry by itself.
        withdrawn.update(s for s in at if at[s] <= end)
        reason = "source_revoked"
        if _TARGETS[i] in withdrawn:
            del pending[i]
        elif not retry and jobs[i][0] in withdrawn:
            pending[i] = 1
        else:
            reason = "committed"
            del pending[i]
            ack[i] = end
        actions.append([i, retry, start, end, reason])
    return {"actions": actions, "ack": ack}


def floor(jobs, changes, profile):
    """Return protected ID mask, minimum missed count, and solo-impossible mask.

    Enumerate every feasible subset of protected originals in EDF order.
    All are initially available and remain authorized through their own
    deadlines, so optional work can follow. Swapping adjacent deadline
    inversions preserves feasibility for a chosen subset on this single lane.
    """
    order, times, due, promised, at, fee, overrun = _prepare(jobs, changes, profile)
    protected = impossible = 0
    # One state per feasible subset. Keep duplicates with equal time and count.
    subsets = [(0, 0)]
    for i in order:
        if i not in promised or any(s in at and at[s] <= due[i] for s in (_TARGETS[i], jobs[i][0])):
            continue
        protected |= 1 << i
        cost = times[i][0] + fee + (4 if overrun == (i, 0) else 0)
        if cost > due[i]:
            impossible |= 1 << i
        subsets += [(t + cost, n + 1) for t, n in subsets if t + cost <= due[i]]
    return protected, protected.bit_count() - max(n for _, n in subsets), impossible
