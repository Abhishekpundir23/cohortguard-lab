"""Independent, single-lane replay for the six captured reports."""


_TARGETS = "ABCDEF"


def _pick(pending, now, withdrawn, jobs, durations, rule, anchors):
    """Choose from the visible queue without access to future withdrawals."""
    if rule == "fifo":
        return next(iter(pending))

    order = sorted(pending, key=lambda i: (jobs[i][3], i))
    if rule == "edf":
        return order[0]
    if rule == "shortest":
        # min preserves the deadline and index ordering on equal costs.
        return min(order, key=lambda i: durations[i][pending[i]])

    if rule in ("moore", "anchor"):
        kept = {}
        mandatory = {i for i in anchors if i in pending and not pending[i] and jobs[i][0] not in withdrawn}
        for i in order:
            aux, _, _, due = jobs[i]
            kept[i] = durations[i][pending[i]]
            if not pending[i] and aux in withdrawn:
                # Budget both the mandatory refusal and clean regeneration.
                kept[i] += durations[i][1]
            while kept and now + sum(kept.values()) > due:
                optional = kept.keys() - mandatory
                if not optional:
                    raise ValueError("mandatory reports cannot meet their deadlines")
                del kept[max(optional, key=lambda j: (kept[j], j))]
        return next(iter(kept), order[0])

    originals = [i for i in order if not pending[i]]
    retries = [i for i in order if pending[i]]
    if not originals or not retries:
        return order[0]
    if rule == "immediate":
        return retries[0]
    if rule == "drain":
        return originals[0]

    def protected(sequence):
        """Replay a proposed prefix under the current permission snapshot."""
        timely = set()
        finish = now
        for i in sequence:
            finish += durations[i][pending[i]]
            aux, _, _, due = jobs[i]
            if not pending[i] and finish <= due and (rule == "blind" or aux not in withdrawn):
                timely.add(i)
        return timely

    prefix = originals[:1] if rule == "head" else originals
    displaced = protected(prefix) - protected([retries[0], *prefix])
    return originals[0] if displaced else retries[0]


def simulate(jobs, changes, rule):
    """Return attempted services and acknowledgment ticks in report order.

    Targets A through F have one capture each at tick zero. An auxiliary
    withdrawal can invalidate a capture but does not follow a clean retry.
    An own-source withdrawal cancels waiting work and denies work in flight.
    """
    if rule not in ("fifo", "immediate", "drain", "edf", "shortest", "guard", "blind", "head",
                    "moore", "anchor"):
        raise ValueError("invalid rule")
    if len(jobs) != len(_TARGETS):
        raise ValueError("expected six reports")
    durations = []
    for aux, passes, cost, due in jobs:
        if (aux not in (None, "X", "Y") or type(due) is not int
                or type(passes) is not int or passes < 1 or type(cost) is not int or cost < 1):
            raise ValueError("invalid report")
        durations.append((cost, 3 + passes + cost))
    changes = tuple(changes)
    for source, tick in changes:
        if source not in (*_TARGETS, "X", "Y") or type(tick) is not int or tick < 0:
            raise ValueError("invalid withdrawal")

    # A report has at most one pending action. A retry joins at the tail.
    pending = dict.fromkeys(range(len(jobs)), 0)
    anchors = set()
    if rule == "anchor":
        # A late original still consumes its slot in the initial EDF plan.
        finish = 0
        for i in sorted(pending, key=lambda j: (jobs[j][3], j)):
            finish += jobs[i][2]
            if finish <= jobs[i][3]:
                anchors.add(i)
    actions = []
    ack = [None] * len(jobs)
    now = 0
    withdrawn = {source for source, tick in changes if tick == 0}
    while pending:
        pending = {i: retry for i, retry in pending.items() if _TARGETS[i] not in withdrawn}
        if not pending:
            break
        i = _pick(pending, now, withdrawn, jobs, durations, rule, anchors)
        retry = pending.pop(i)
        end = now + durations[i][retry]
        # Changes on the finish tick precede the release check.
        withdrawn.update(source for source, tick in changes if now < tick <= end)
        reason = "source_revoked"
        if _TARGETS[i] not in withdrawn:
            if not retry and jobs[i][0] in withdrawn:
                pending[i] = 1
            else:
                ack[i] = end
                reason = "committed"
        actions.append([i, retry, now, end, reason])
        now = end
    return {"actions": actions, "ack": ack}
