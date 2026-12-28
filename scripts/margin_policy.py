"""Dispatch in quarter ticks without exposing future service or withdrawals."""

from heapq import heappop, heappush

from .drain_inputs import TARGETS
from .drain_policy import commitments, length
from .margin_inputs import RULES, charge, overrun


def _scan(order, start, costs, due, required=0):
    """Heap contains only optional jobs. An empty prefix cannot be overloaded."""
    kept = 0
    optional = []
    for i in order:
        kept |= 1 << i
        start += costs[i]
        if not required & (1 << i):
            heappush(optional, (-costs[i], -i))
        while kept and start > due[i]:
            if not optional:
                return None
            cost, index = heappop(optional)
            start += cost
            kept &= ~(1 << -index)
    return kept


class Dispatcher:
    def __init__(self, jobs, fee):
        self.jobs = jobs
        self.fee = fee
        self.promised = commitments(jobs)
        self.due = tuple(4 * job[3] for job in jobs)
        self.order = sorted(range(6), key=self.due.__getitem__)
        self.costs = [(4 * length(job, 0), 4 * length(job, 1)) for job in jobs]

    def choose(self, rule, pending, now, revoked, paid):
        """Return job index and whether the old anchor needed its fallback."""
        order = [i for i in self.order if i in pending]
        if rule in ("drain", "guard"):
            first = next((i for i in order if not pending[i]), None)
            if first is None:
                return order[0], False
            retry = next((i for i in order if pending[i]), None)
            if rule == "drain" or retry is None:
                return first, False
            for i in order:
                if not pending[i]:
                    now += self.costs[i][0]
                    if self.jobs[i][0] not in revoked and 0 <= self.due[i] - now < self.costs[retry][1]:
                        return first, False
            return retry, False

        # Charge every remaining dispatch once, including the validation
        # before any predictable clean retry. The first fee was already paid.
        priced = rule in ("priced", "flat", "margin")
        fee = self.fee if priced else 0
        start = now - fee + (4 if rule == "flat" and not paid else 0)
        costs = [0] * 6
        live = []
        for i in order:
            retry = pending[i]
            costs[i] = self.costs[i][retry] + fee
            if not retry:
                if self.jobs[i][0] in revoked:
                    costs[i] += self.costs[i][1] + fee
                elif self.promised & (1 << i):
                    live.append(i)
        if rule == "first" and live:
            return live[0], False

        due = self.due
        required = 0
        if rule == "anchor":
            required = sum(1 << i for i in live)
        elif priced:
            required = _scan(live, start, costs, due)
            if rule == "margin" and not paid:
                # Keep the same nominally feasible commitments. Withhold
                # slack only where a delay can still displace one of them.
                due = list(due)
                finish = start
                for i in live:
                    if required & (1 << i):
                        finish += costs[i]
                        due[i] -= min(4, due[i] - finish)

        kept = _scan(order, start, costs, due, required)
        if kept is None:
            if rule != "anchor" or not live:
                raise ValueError("inconsistent feasible set")
            return live[0], True
        return next((i for i in order if kept & (1 << i)), order[0]), False


def serve(dispatcher, rule, broker):
    if rule not in RULES:
        raise ValueError("unknown rule")
    pending = dict.fromkeys(range(6), 0)
    actions, ack = [], [None] * 6
    now = fallbacks = 0
    paid = False
    while pending:
        start = now + dispatcher.fee
        revoked = broker.withdrawn(start)
        for source in revoked:
            if source in TARGETS:
                pending.pop(TARGETS.index(source), None)
        if not pending:
            break
        i, fallback = dispatcher.choose(rule, pending, start, revoked, paid)
        fallbacks += fallback
        retry = pending.pop(i)
        now, reason = broker.execute(i, retry, start)
        duration = now - start - dispatcher.costs[i][retry]
        if duration not in (0, 4) or (duration and paid):
            raise ValueError("unexpected service charge")
        paid |= bool(duration)
        actions.append([i, retry, start, now, reason])
        if reason == "committed":
            ack[i] = now
        elif reason == "source_revoked":
            if not retry and TARGETS[i] not in broker.withdrawn(now):
                pending[i] = 1
        else:
            raise ValueError("unexpected store decision")
    return dict(actions=actions, ack=ack), fallbacks


class Model:
    """Logical observations for the screen. Real releases use SQLite."""

    def __init__(self, jobs, changes, profile):
        charge(profile)
        self.jobs, self.profile = jobs, profile
        self.events = [(s, 4 * t) for s, t in changes]

    def withdrawn(self, now):
        return frozenset(s for s, tick in self.events if tick <= now)

    def execute(self, i, retry, start):
        end = start + 4 * length(self.jobs[i], retry) + overrun(self.profile, i, retry)
        lost = self.withdrawn(end)
        denied = TARGETS[i] in lost or (not retry and self.jobs[i][0] in lost)
        return end, "source_revoked" if denied else "committed"
