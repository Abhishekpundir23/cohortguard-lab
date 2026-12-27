"""One worker choice for a ready EDF queue. All service costs are logical ticks.

Slots 0 and 1 have distinct, still-authorized residents. A new generation is
next, followed by work on the two existing generations. This module has no
event schedule, authority API or access to the store.
"""

from dataclasses import dataclass
from typing import NamedTuple


@dataclass(frozen=True)
class Ready:
    names: tuple[str, str, str]  # two residents in startup order, then new generation
    jobs: tuple[tuple[str, int, int], ...]  # source, service ticks, absolute deadline
    focus_deadline: int

    def __post_init__(self):
        if len(self.names) != 3 or len(set(self.names)) != 3:
            raise ValueError("three distinct generations required")
        if not self.jobs or {s for s, _, _ in self.jobs} != set(self.names[:2]):
            raise ValueError("both resident sources must have pending reports")
        last = self.focus_deadline
        for _, work, deadline in self.jobs:
            if type(work) is not int or work <= 0 or type(deadline) is not int or deadline < last:
                raise ValueError("invalid work or EDF order")
            last = deadline


class Loss(NamedTuple):
    reload: int
    retry: int


# Warmups finish at 4 and 8. A cold focus scan takes 2 + 1 ticks.
# Two ticks of bookkeeping follow focus disposition. Reset costs one.
FOCUS_ACK = 11
TAIL_START = FOCUS_ACK + 2
RELOAD = 1 + 2
RETRY = RELOAD + 1
ACTIONS = ("mix0", "mix1", "clean0", "clean1")


def losses(ready):
    """Count deadlines crossed by two distinct delays, once per potential partner."""
    costs = []
    for partner in ready.names[:2]:
        finish, survivor_finish = TAIL_START, TAIL_START
        reload_loss = 0
        retry_loss = int(FOCUS_ACK <= ready.focus_deadline < FOCUS_ACK + RETRY)
        cold = False
        for source, work, deadline in ready.jobs:
            finish += work
            cold |= source == partner
            if cold and finish <= deadline < finish + RELOAD:
                reload_loss += 1
            if source != partner:
                # If the partner disappears in flight, its pending work is
                # canceled on either placement. Only the other source remains.
                survivor_finish += work
                if survivor_finish <= deadline < survivor_finish + RETRY:
                    retry_loss += 1
        costs.append(Loss(reload_loss, retry_loss))
    return tuple(costs)


def select(ready, *, reload_weight=2, retry_weight=1):
    """Two possible windows for a lost warm copy, one for a collateral retry.

    Weights count branches of the thought experiment, not fitted probabilities.
    Zero weights remove the corresponding impact only from scheduling.
    """
    costs = losses(ready)
    rank = [reload_weight * c.reload + retry_weight * c.retry for c in costs]
    return _choose(ready, rank)


def _choose(ready, rank):
    # On equal scores keep the first needed source clean. No future offers.
    if rank[0] == rank[1]:
        return "mix1" if ready.jobs[0][0] == ready.names[0] else "mix0"
    return "mix0" if rank[0] < rank[1] else "mix1"


def policies(ready):
    """Lower rank makes a source more expendable. All rules keep EDF order."""
    elapsed = TAIL_START
    margins = []
    for source, work, deadline in ready.jobs:
        elapsed += work
        margins.append((source, work, deadline - work, deadline - elapsed))
    by_source = [[r for r in margins if r[0] == s] for s in ready.names[:2]]
    costs = losses(ready)
    return {
        "both": select(ready),
        "reload_only": select(ready, retry_weight=0),
        "retry_only": select(ready, reload_weight=0),
        "reload_first": _choose(ready, costs),
        "retry_first": _choose(ready, [(c.retry, c.reload) for c in costs]),
        "no_collateral": select(ready, reload_weight=0, retry_weight=0),
        "next_use": "mix" + str(1 - ready.names.index(ready.jobs[0][0])),
        "tightest": _choose(ready, [-min(r[2] for r in group) for group in by_source]),
        "slack": _choose(ready, [-min(r[3] for r in group) for group in by_source]),
        "most_jobs": _choose(ready, [len(group) for group in by_source]),
        "most_work": _choose(ready, [sum(r[1] for r in group) for group in by_source]),
        "recent": "mix1",  # latest warmup
        "affinity": "clean0",  # reset oldest, then go back to dedicated home slots
        "affinity_recent": "clean1",
    }
