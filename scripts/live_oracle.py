"""Reconstruct a dispatch from the decision's published view and pilot costs."""

from .live_inputs import (
    CHOOSE, CHOOSE_EXTRA, COMMIT, COMMIT_EXTRA, INIT, RECORD, RECORD_EXTRA,
    REFUSAL, REFUSAL_EXTRA, REGEN, REGEN_EXTRA,
)


def schedule(jobs):
    """Compute deadlines and freeze the original promises before any change."""
    slot = COMMIT + CHOOSE
    deadlines = tuple((label - 3) * slot if label <= 16 else (label - 11) * slot + REGEN[2]
                      for _, _, _, label in jobs)
    order = sorted(range(len(jobs)), key=deadlines.__getitem__)
    promised = frozenset(i for rank, i in enumerate(order, 1)
                         if INIT + rank * slot <= deadlines[i])
    return deadlines, promised


def _forecast(job, retry, revoked):
    auxiliary, passes, _, _ = job
    parts = [(CHOOSE, CHOOSE_EXTRA), (COMMIT, COMMIT_EXTRA)]
    if retry or auxiliary in revoked:
        parts.append((REGEN[passes], REGEN_EXTRA[passes]))
        if not retry:
            parts.extend(((CHOOSE, CHOOSE_EXTRA), (REFUSAL, REFUSAL_EXTRA),
                          (RECORD, RECORD_EXTRA)))
    return sum(t for t, _ in parts), max(extra for _, extra in parts)


def _keep(order, now, durations, deadlines, mandatory=()):
    """Remove the longest optional item from an overloaded prefix."""
    kept = []
    for i in order:
        kept.append(i)
        while kept and now + sum(durations[j] for j in kept) > deadlines[i]:
            choices = [j for j in kept if j not in mandatory]
            if not choices:
                return None
            kept.remove(max(choices, key=lambda j: (durations[j], j)))
    return kept


def _best(order, required, now, durations, extras, deadlines, reserve):
    """Enumerate feasible EDF sequences by extending the prefix one item at a time."""
    slack = {}
    finish = now
    for i in required:
        finish += durations[i]
        slack[i] = deadlines[i] - finish

    def visit(pos, elapsed, largest):
        if pos == len(order):
            return ()
        i = order[pos]
        extra = max(largest, extras[i])
        end = elapsed + durations[i]
        allowance = min(extra, slack[i]) if reserve and i in slack else 0
        taken = None
        if end + allowance <= deadlines[i]:
            suffix = visit(pos + 1, end, extra)
            if suffix is not None:
                taken = (i,) + suffix
        if i in slack:
            return taken
        skipped = visit(pos + 1, elapsed, largest)
        # Including the earlier position wins any tie on cardinality.
        if skipped is None or (taken is not None and len(taken) >= len(skipped)):
            return taken
        return skipped

    best = visit(0, now, 0)
    if best is None:
        raise ValueError("required promises alone should fit")
    return best


def choose(rule, jobs, pending, now, revoked):
    """Pending already excludes targets withdrawn in this view."""
    if not pending or rule not in ("reserve", "priced", "first", "anchor", "moore"):
        raise ValueError("invalid dispatch")
    deadlines, promised = schedule(jobs)
    order = sorted(pending, key=lambda i: (deadlines[i], i))
    live = [i for i in order if i in promised and not pending[i] and jobs[i][0] not in revoked]
    if rule == "first" and live:
        return live[0]
    durations, extras = {}, {}
    for i in order:
        durations[i], extras[i] = _forecast(jobs[i], pending[i], revoked)
    if rule in ("priced", "reserve"):
        required = _keep(live, now, durations, deadlines)
        chosen = _best(order, required, now, durations, extras, deadlines, rule == "reserve")
    else:
        chosen = _keep(order, now, durations, deadlines, live if rule == "anchor" else ())
        if chosen is None:
            return live[0]
    return chosen[0] if chosen else order[0]
