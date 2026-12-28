"""One nonpreemptive lane for escrow release and clean regeneration.

Only pick() chooses service order. It sees the current queue and withdrawals,
never the timing of future changes or any authority to release a report.
"""

from heapq import heappop, heappush

from .drain_inputs import RULES, TARGETS


def commitments(jobs):
    """Bit mask of reports timely in the initial full earliest-deadline order."""
    mask = end = 0
    for i in sorted(range(len(jobs)), key=lambda j: (jobs[j][3], j)):
        end += jobs[i][2]
        if end <= jobs[i][3]:
            mask |= 1 << i
    return mask


def length(job, retry):
    return job[2] + (3 + job[1] if retry else 0)


def retained(jobs, ordered, now, revoked, promises):
    """Forecast an EDF prefix, dropping only optional jobs on overload.

    The promise mask is fixed at capture. A retry cannot inherit a promise
    because it has lost the original read set. Charge a known stale original
    for validation AND the future repair, but dispatch only one action.
    """
    optional = []
    kept = 0
    for i, retry in ordered:
        job = jobs[i]
        stale = not retry and job[0] in revoked
        cost = length(job, retry) + (length(job, 1) if stale else 0)
        now += cost
        kept |= 1 << i
        if stale or retry or not promises & (1 << i):
            heappush(optional, (-cost, -i))
        while kept and now > job[3]:
            if not optional:
                raise ValueError("infeasible deadline commitment")
            negative, index = heappop(optional)
            now += negative
            kept &= ~(1 << -index)
    return kept


def pick(rule, jobs, pending, now, revoked, promises):
    if rule not in RULES or not pending:
        raise ValueError("expected a named rule and pending work")
    if rule == "fifo":
        return pending[0]
    order = sorted(pending, key=lambda task: (jobs[task[0]][3], task[0]))
    if rule == "edf":
        return order[0]
    if rule == "shortest":
        return min(order, key=lambda t: length(jobs[t[0]], t[1]))
    if rule in ("moore", "anchor"):
        allowed = retained(jobs, order, now, revoked, promises if rule == "anchor" else 0)
        return next((task for task in order if allowed & (1 << task[0])), order[0])

    original = [task for task in order if not task[1]]
    repair = next((task for task in order if task[1]), None)
    if not original or repair is None:
        return order[0]
    if rule == "drain":
        return original[0]
    if rule == "immediate":
        return repair

    # A retry simply shifts the original service sequence by its cost.
    delay = length(jobs[repair[0]], 1)
    for i, _ in (original[:1] if rule == "head" else original):
        aux, _, cost, due = jobs[i]
        now += cost
        if (rule == "blind" or aux not in revoked) and 0 <= due - now < delay:
            return original[0]
    return repair


def serve(jobs, rule, broker):
    """The policy dispatches. Only the broker can return a commit outcome."""
    promises = commitments(jobs)
    pending = [(i, 0) for i in range(len(jobs))]
    ack, actions = [None] * len(jobs), []
    now = 0
    while pending:
        revoked = broker.withdrawn(now)
        pending = [task for task in pending if TARGETS[task[0]] not in revoked]
        if not pending:
            break
        i, retry = pick(rule, jobs, pending, now, revoked, promises)
        pending.remove((i, retry))
        end = now + length(jobs[i], retry)
        reason = broker.attempt(i, retry, now, end)
        actions.append([i, retry, now, end, reason])
        if reason == "committed":
            ack[i] = end
        elif reason == "source_revoked":
            if not retry and TARGETS[i] not in broker.withdrawn(end):
                pending.append((i, 1))
        else:
            raise ValueError("unexpected store outcome")
        now = end
    return dict(actions=actions, ack=ack)


class Model:
    """Logical grid only. Never used to authorize an actual store insert."""

    def __init__(self, jobs, changes):
        self.jobs = jobs
        self.at = dict(changes)

    def withdrawn(self, tick):
        return frozenset(s for s, t in self.at.items() if t <= tick)

    def attempt(self, i, retry, start, end):
        lost = self.withdrawn(end)
        if TARGETS[i] in lost or (not retry and self.jobs[i][0] in lost):
            return "source_revoked"
        return "committed"
