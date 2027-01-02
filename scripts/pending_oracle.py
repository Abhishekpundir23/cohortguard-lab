"""Independent enumeration of pending work orders and settlement timelines."""

from itertools import permutations


_MS = 1_000_000


def _finish(order, costs, resume, settlement):
    """Return customer completion times measured from the original request."""
    clock = _MS
    times = {}
    for i in order:
        if clock >= settlement:
            break
        clock += costs[i]
        times[i] = 10 * _MS + clock
    clock = max(clock, settlement)
    for i, duration, allowed in resume:
        if i in times:
            continue
        clock += duration
        if allowed:
            times[i] = 10 * _MS + clock
    return times


def _boundaries(order, costs, resume, due):
    """Include the first integer tick of each distinct timing regime.

    Between launches the broker must finish the current job, so every reply
    time is constant. Once the whole order finishes, the remaining replies
    move with settlement. Each then crosses its deadline at most once.
    """
    clock = _MS
    points = {0, clock + 1}
    for i in order:
        clock += costs[i]
        points.add(clock + 1)
    at_end = _finish(order, costs, resume, clock)
    for i, end in at_end.items():
        if i not in order and end <= due[i]:
            points.add(clock + due[i] - end + 1)
    return points


def _safe(order, costs, resumes, due):
    for resume in resumes:
        points = _boundaries((), costs, resume, due) | _boundaries(order, costs, resume, due)
        for tick in points:
            wait = _finish((), costs, resume, tick)
            fill = _finish(order, costs, resume, tick)
            if any(end <= due[i] < fill[i] for i, end in wait.items()):
                return False
    return True


def oracle(jobs, notice):
    """Compare every ordered subset for both abort and durable withdrawal."""
    if len(jobs) != 6:
        raise ValueError("expected six reports")
    for group, size, deadline in jobs:
        if (group not in ("X", "Y") or type(size) is not int or size not in (4, 6, 8)
                or type(deadline) is not int or deadline < 0):
            raise ValueError("invalid report")
    if notice not in ("A", "V" + jobs[0][0]):
        raise ValueError("expected a matching notice")

    due = [job[2] for job in jobs]
    detail = [(27 + 2 * size) * _MS for _, size, _ in jobs]
    view = [group == jobs[0][0] for group, _, _ in jobs]
    costs = [27 * _MS if view[i] else detail[i] for i in range(6)]
    ranked = sorted(range(1, 6), key=lambda i: (due[i], i))
    eager = [i for i in ranked if notice == "A" or not view[i]]
    abort = [(0, 17 * _MS, True)]
    withdraw = [(0, 5 * _MS if notice == "A" else 5 * _MS + detail[0], notice != "A")]
    for i in ranked:
        abort.append((i, costs[i], True))
        repair = view[i] and notice != "A"
        withdraw.append((i, 10 * _MS + detail[i] if repair else costs[i], True))
    resumes = (abort, withdraw)

    slack = []
    for n in range(1, len(eager) + 1):
        prefix = eager[:n]
        elapsed = 11 * _MS + sum(costs[i] for i in prefix)
        if all(not r[0][2] or elapsed + r[0][1] <= due[0] for r in resumes):
            slack = prefix

    def objective(order):
        return (-len(order), -sum(costs[i] for i in order), tuple((due[i], i) for i in order))

    orders = (order for n in range(len(eager) + 1) for order in permutations(eager, n))
    guard = min((o for o in orders if _safe(o, costs, resumes, due)), key=objective)
    return dict(wait=[], cancel=eager.copy(), eager=eager, slack=slack, guard=list(guard))
