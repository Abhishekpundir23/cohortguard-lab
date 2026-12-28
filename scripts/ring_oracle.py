"""Independent tick simulator for three workers with cyclic prior reads."""


def simulate(names, old, jobs, focus_deadline, action, change=None):
    """Return (task, disposition, acknowledgment, credit, repair) per offer.

    Jobs are ordered (home source, passes, absolute deadline) triples.
    Withdrawal takes effect before a read or release on the same tick.
    """
    left, middle, right, focus = names
    homes = (left, middle, right)
    old = tuple(old)
    if len(set(names)) != 4 or old not in ((middle, right, left), (right, left, middle)):
        raise ValueError("expected four distinct generations and a cyclic history")
    if action not in ("mix0", "mix1", "mix2", "clean0", "clean1", "clean2"):
        raise ValueError("unknown placement")
    if change is not None and (len(change) != 2 or change[0] not in names
                               or type(change[1]) is not int or change[1] not in (26, 29, 31)):
        raise ValueError("unknown withdrawal")
    if type(focus_deadline) is not int:
        raise ValueError("invalid focus deadline")

    cached = [set(), set(), set()]
    exposed = [set(), set(), set()]
    tick = 0

    def revoked():
        return change[0] if change is not None and tick >= change[1] else None

    def scan(slot, source, passes):
        nonlocal tick
        exposed[slot].add(source)
        if source not in cached[slot]:
            cached[slot].add(source)
            tick += 2
        tick += passes

    def report(task, source, passes, deadline, slot, fresh):
        nonlocal tick
        if source == revoked():
            return task, "withdrawn", None, False, False
        for repair in (False, True):
            if fresh or repair or revoked() in exposed[slot]:
                cached[slot].clear()
                exposed[slot].clear()
                tick += 1
            if source == revoked():
                return task, "read_revoked", None, False, repair
            scan(slot, source, passes)
            if source == revoked():
                return task, "required_revoked", None, False, repair
            if revoked() not in exposed[slot]:
                return task, "stored", tick, tick <= deadline, repair
            # Only a collateral denial can reach the one clean retry.
        raise AssertionError("clean retry had collateral exposure")

    rows = []
    for slot, home in enumerate(homes):
        rows.append(report(f"warm{slot}", home, 1, 4 + 7 * slot, slot, True))
        scan(slot, old[slot], 1)
        cached[slot].remove(old[slot])  # Keep the epoch's read history.
    for slot, home in enumerate(homes):
        scan(slot, home, 1)
    if tick != 24:
        raise AssertionError("unexpected decision time")

    rows.append(report("focus", focus, 1, focus_deadline, int(action[-1]), action.startswith("clean")))
    tick += 2
    last = focus_deadline
    for i, (source, passes, deadline) in enumerate(jobs):
        if source not in homes or type(passes) is not int or passes <= 0:
            raise ValueError("expected a positive home-source task")
        if type(deadline) is not int or deadline < last:
            raise ValueError("invalid EDF order")
        last = deadline
        slot = homes.index(source)
        rows.append(report(f"q{i}", source, passes, deadline, slot, source not in cached[slot]))
    return rows
