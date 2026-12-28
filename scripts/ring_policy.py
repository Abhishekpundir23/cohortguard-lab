"""One deadline decision with three warm workers. No clock or release access."""

from dataclasses import dataclass

MIX = ("mix0", "mix1", "mix2")
CLEAN = ("clean0", "clean1", "clean2")
ACTIONS = MIX + CLEAN


@dataclass(frozen=True)
class Ready:
    names: tuple[str, str, str, str]  # three homes, then a new source
    jobs: tuple[tuple[str, int, int], ...]
    focus_deadline: int

    def __post_init__(self):
        if len(self.names) != 4 or len(set(self.names)) != 4:
            raise ValueError("expected four different sources")
        if {s for s, _, _ in self.jobs} != set(self.names[:3]):
            raise ValueError("all three homes must be pending")
        if type(self.focus_deadline) is not int:
            raise ValueError("invalid focus deadline")
        last = self.focus_deadline
        for _, passes, deadline in self.jobs:
            if type(passes) is not int or passes < 1 or type(deadline) is not int or deadline < last:
                raise ValueError("invalid work or deadline order")
            last = deadline


def rotations(names):
    a, b, e, _ = names
    return ((b, e, a), (e, a, b))


def estimate(ready, old, *, other_workers=True):
    """Score the nine modeled branches by adding marginal deadline losses.

    Each source withdrawal can trigger a retry on two different placements.
    Compute that loss once per source, accounting for the survivor whose
    epoch also saw the source. Reset alternatives have their own cold costs.
    """
    homes = ready.names[:3]
    if tuple(old) not in rotations(ready.names):
        raise ValueError("expected one of the two rotations")

    def timely(finish=27, lost=None, cold=()):
        # Both modeled windows close by suffix dispatch. Losing C during
        # its own scan is charged separately, since its scan still costs time.
        count = 3 + (finish <= ready.focus_deadline)
        elapsed = finish + 2
        reloads = set(cold)
        for source, work, deadline in ready.jobs:
            if source != lost:
                if source in reloads:
                    elapsed += 3
                    reloads.remove(source)
                elapsed += work
                count += elapsed <= deadline
        return count

    warm = timely()
    # A hypothetical extra slot with no home gives a common reference for
    # unchanged and C-withdrawal cases. This is arithmetic, never an action.
    base = 3 * warm - int(27 <= ready.focus_deadline)
    retry = {}
    affected = {}
    for source in homes:
        # Withdrawing a home cancels its own jobs and costs the OTHER
        # survivor that saw it a reload. This persists after eviction.
        affected[source] = (homes[old.index(source)],) if other_workers else ()
        normal = timely(27, source, affected[source])
        base += 2 * normal
        retry[source] = normal - timely(31, source, affected[source])

    scores = {}
    for slot, home in enumerate(homes):
        reload_loss = warm - timely(cold=(home,))
        partner = old[slot]
        partner_loss = retry[partner]
        if not other_workers:
            # Even the local approximation charges its own slot for both a
            # retry during C and a forced reload after C.
            partner_loss = (2 * timely(27, partner) - timely(31, partner, (home,))
                            - timely(27, partner, (home,)))
        scores[MIX[slot]] = base - 2 * reload_loss - retry[home] - partner_loss
        # Reset adds one tick to C and loses this home once. Use a set in
        # timely() to avoid double charging when both causes hit one slot.
        clean = 3 * timely(28, cold=(home,)) - int(28 <= ready.focus_deadline)
        for source in homes:
            clean += 2 * timely(28, source, (*affected[source], home))
        scores[CLEAN[slot]] = clean
    return scores


def preferences(ready):
    order = [s for s, _, _ in ready.jobs]
    slots = sorted(range(3), key=lambda i: -order.index(ready.names[i]))
    return tuple(group[i] for group in (MIX, CLEAN) for i in slots)


def restricted(ready):
    """Maximize the joint score without observing which rotation occurred."""
    alternatives = [estimate(ready, old) for old in rotations(ready.names)]
    return max(preferences(ready), key=lambda a: sum(scores[a] for scores in alternatives))


def policies(ready, old, scores):
    """All identity-aware controls use the same pre-dispatch observations."""
    order = preferences(ready)
    local = estimate(ready, old, other_workers=False)

    def work(source):
        return sum(passes for s, passes, _ in ready.jobs if s == source)

    def first(source):
        return next(deadline for s, _, deadline in ready.jobs if s == source)

    return {
        "informed": max(order, key=scores.get),
        "mix_only": max(order[:3], key=scores.get),
        "local": max(order, key=local.get),
        "next_use": order[0],
        "most_work": min(order[:3], key=lambda a: work(ready.names[int(a[-1])])),
        "partner_deadline": max(order[:3], key=lambda a: first(old[int(a[-1])])),
        "partner_work": min(order[:3], key=lambda a: work(old[int(a[-1])])),
        **{action: action for action in CLEAN},
    }
