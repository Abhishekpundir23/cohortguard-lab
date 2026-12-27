"""Pure dispatch choices for the three preregistered report baselines.

The broker supplies one immutable view and performs every authority check.
The order of arrived offers preserves the original index for ties.
"""

from dataclasses import dataclass

from .wall_clock import POLICIES, View


@dataclass(frozen=True)
class Slot:
    """Observed reads in the current epoch and the last dispatch ordinal."""

    origins: frozenset[str]
    last_used: int


@dataclass(frozen=True)
class Choice:
    task_id: str
    slot: int | None
    action: str


def choose(policy: str, view: View, done: frozenset[str],
           slots: tuple[Slot | None, Slot | None]) -> Choice | None:
    """Select one pending recipe, then choose a worker using only local history."""
    if policy not in POLICIES or len(slots) != 2:
        raise ValueError("expected a registered policy and two worker slots")

    def priority(offer):
        return (offer.deadline, offer.arrival) if policy == "edf" else (offer.arrival,)

    ready = (o for o in view.arrived if o.task_id not in done and o.arrival <= view.now_ns)
    # min retains the first index on a tie. Late and withdrawn offers stay in order.
    offer = min(ready, key=priority, default=None)
    if offer is None:
        return None
    if offer.source in view.revoked:
        return Choice(offer.task_id, None, "withdrawn")

    eligible = []
    for index, slot in enumerate(slots):
        if slot is None or not slot.origins.isdisjoint(view.revoked):
            continue
        if policy == "affinity" and slot.origins != {offer.source}:
            continue
        eligible.append((offer.source not in slot.origins, -slot.last_used, index))
    if eligible:
        return Choice(offer.task_id, min(eligible)[2], "reuse")
    if None in slots:
        return Choice(offer.task_id, slots.index(None), "start")
    oldest = min(range(2), key=lambda i: slots[i].last_used)
    return Choice(offer.task_id, oldest, "reset")
