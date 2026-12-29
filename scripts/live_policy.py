"""Choose the next report from current inbox state and measured service costs.

All predictions start at the instant of the dispatch view. Only the broker
may use the result, and it must still obtain a decision from the store.
"""

from itertools import combinations

from .live_inputs import (CHOOSE, CHOOSE_EXTRA, COMMIT, COMMIT_EXTRA, INIT, RECORD,
                          RECORD_EXTRA, REFUSAL, REFUSAL_EXTRA, REGEN, REGEN_EXTRA)
from .margin_policy import _scan


SLOT = CHOOSE + COMMIT
STORE_EXTRA = max(CHOOSE_EXTRA, COMMIT_EXTRA)


def _deadline(label):
    if 4 <= label <= 16:
        return (label - 3) * SLOT
    if 17 <= label <= 24:
        return (label - 11) * SLOT + REGEN[2]
    raise ValueError("invalid deadline label")


def _extend(order, now, costs, extras, due, required, reserve):
    """Find a largest EDF extension of the required set, breaking ties by EDF."""
    optional = []
    slack = {}
    finish = now
    for i in order:
        if required & (1 << i):
            finish += costs[i]
            slack[i] = due[i] - finish
        else:
            optional.append(i)

    # At most six jobs. Combinations visits equal-sized choices in EDF order.
    for count in range(len(optional), -1, -1):
        for subset in combinations(optional, count):
            finish = now
            largest = 0
            kept = required
            for i in order:
                if i not in slack and i not in subset:
                    continue
                kept |= 1 << i
                finish += costs[i]
                largest = max(largest, extras[i])
                pad = min(largest, slack[i]) if reserve and i in slack else 0
                if finish + pad > due[i]:
                    break
            else:
                return kept
    raise ValueError("infeasible required set")


class Dispatcher:
    def __init__(self, jobs):
        if len(jobs) != 6:
            raise ValueError("expected six reports")
        self.jobs = tuple(tuple(job) for job in jobs)
        self.due = tuple(_deadline(job[3]) for job in self.jobs)
        self.order = sorted(range(6), key=self.due.__getitem__)
        self.promised = frozenset(i for rank, i in enumerate(self.order, 1)
                                  if INIT + rank * SLOT <= self.due[i])

    def choose(self, rule, pending, now, revoked):
        """Pending maps each remaining report to its original (0) or retry (1)."""
        if rule not in ("reserve", "priced", "anchor", "first", "moore") or not pending:
            raise ValueError("unknown rule or empty queue")
        order = [i for i in self.order if i in pending]
        costs = [SLOT] * 6
        extras = [STORE_EXTRA] * 6
        live = []
        for i in order:
            aux, passes, _, _ = self.jobs[i]
            if pending[i] or aux in revoked:
                # One clean rebuild, then its own release. A stale original
                # must first be dispatched and refused by the store.
                costs[i] += REGEN[passes]
                extras[i] = max(extras[i], REGEN_EXTRA[passes])
                if not pending[i]:
                    costs[i] += CHOOSE + REFUSAL + RECORD
                    extras[i] = max(extras[i], REFUSAL_EXTRA, RECORD_EXTRA)
            elif i in self.promised:
                live.append(i)

        if rule == "first" and live:
            return live[0]
        if rule in ("priced", "reserve"):
            required = _scan(live, now, costs, self.due)
            kept = _extend(order, now, costs, extras, self.due, required, rule == "reserve")
        else:
            mandatory = sum(1 << i for i in live) if rule == "anchor" else 0
            kept = _scan(order, now, costs, self.due, mandatory)
            if kept is None:
                return live[0]
        return next((i for i in order if kept & (1 << i)), order[0])
