"""Estimate deadline credit from current exposure sets, without reading future events.

The two-slot experiment makes one decision at tick 16. Each of the four
grants can be withdrawn during or just after the focus report. Weight the
eight possibilities and no change equally. The scheduler cannot release work.
"""

from .placement_policy import ACTIONS, RELOAD, RETRY, Ready, policies


def project(ready, spare, origins, action):
    """Compute nine deadline counts by delay arithmetic, in grant order."""
    a, b, focus = ready.names
    if action not in ACTIONS or spare in ready.names:
        raise ValueError("invalid action or spare")
    grants = (*ready.names, spare)
    if len(origins) != 2 or any(home not in seen or not seen <= {a, b, spare}
                               for home, seen in zip((a, b), origins)):
        raise ValueError("invalid worker history")
    slot, reset = int(action[-1]), action.startswith("clean")

    def credit(lost=None, during=False):
        # A fresh worker has no previous exposure. Only a collateral
        # denial during focus adds a retry, with reset, load and one pass.
        retry = during and not reset and lost in origins[slot]
        finish = 19 + reset + RETRY * retry
        total = 2 + (not (during and lost == focus) and finish <= ready.focus_deadline)
        # Both modeled windows have closed before the suffix starts.
        # Losing C also invalidates a mixed worker's old warm copy.
        cold = [lost in seen for seen in origins]
        cold[slot] |= reset or lost == focus
        finish += 2
        for source, work, deadline in ready.jobs:
            if source == lost:
                continue
            home = int(source == b)
            finish += work + RELOAD * cold[home]
            cold[home] = False
            total += finish <= deadline
        return total

    return (credit(),) + tuple(credit(s, during) for during in (True, False) for s in grants)


def ranks(ready, spare, origins):
    return {action: sum(project(ready, spare, origins, action)) for action in ACTIONS}


def prior(ready):
    # Translate the old warm-up clock by the eight private scan ticks.
    return policies(Ready(ready.names, tuple((s, w, d - 8) for s, w, d in ready.jobs),
                          ready.focus_deadline - 8))


def choose(ready, scores):
    """Prefer preserving the next home on ties, then mixing, then reset by index."""
    return max((prior(ready)["next_use"], *ACTIONS), key=scores.__getitem__)


def informed(ready, spare, origins):
    return choose(ready, ranks(ready, spare, origins))


def inferred(ready, spare, left_overlaps):
    """A one-bit comparator specific to this pair, using its known construction."""
    a, b, _ = ready.names
    return ({a, b}, {b, spare}) if left_overlaps else ({a, spare}, {a, b})


def one_bit(ready, spare, left_overlaps):
    return informed(ready, spare, inferred(ready, spare, left_overlaps))


def restricted(ready, spare):
    """Optimal common decision under the two equally weighted histories.

    This rule knows the entire design, including how the hidden states were
    constructed. It cannot observe which of them occurred in this instance.
    """
    first, second = (ranks(ready, spare, inferred(ready, spare, bit)) for bit in (True, False))
    return choose(ready, {action: first[action] + second[action] for action in ACTIONS})
