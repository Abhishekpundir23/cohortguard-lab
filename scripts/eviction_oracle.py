"""Independent tick simulation with separate cached keys and epoch read sets."""


def simulate(names, old, jobs, focus_deadline, action, change=None):
    """Return (task, disposition, acknowledgment, credit, repair) per offer.

    The caller chooses a fixed action and supplies already ordered EDF jobs
    (source, work, absolute deadline). A withdrawal wins all clock ties.
    """
    left, right, focus, spare = names
    old = tuple(old)
    if len(set(names)) != 4 or old not in ((right, spare), (spare, left)):
        raise ValueError("expected four distinct generations and a paired history")
    if action not in ("mix0", "mix1", "clean0", "clean1"):
        raise ValueError("unknown placement")
    if change is not None and (len(change) != 2 or change[0] not in names or change[1] not in (18, 21, 23)):
        raise ValueError("unknown withdrawal")

    home = {left: 0, right: 1}
    cached = [set(), set()]
    exposed = [set(), set()]
    tick = 0

    def revoked():
        return change[0] if change is not None and tick >= change[1] else None

    def run(task, source, work, deadline, slot, fresh):
        nonlocal tick
        keys, origins = cached[slot], exposed[slot]
        if source == revoked():
            return task, "withdrawn", None, False, False
        for repair in (False, True):
            if fresh or repair or revoked() in origins:
                tick += 1
                keys.clear()
                origins.clear()
            if source == revoked():
                return task, "read_revoked", None, False, repair
            origins.add(source)
            if source not in keys:
                keys.add(source)
                tick += 2
            tick += work
            if source == revoked():
                return task, "required_revoked", None, False, repair
            if revoked() not in origins:
                return task, "stored", tick, tick <= deadline, repair
            # A collateral denial allows one clean retry on the same slot.
        raise AssertionError("unexpected collateral denial in a clean slot")

    rows = []
    for slot, source in enumerate((left, right)):
        rows.append(run(f"warm{slot}", source, 1, 4 + 8 * slot, slot, True))
        # Private prefetch and eviction cost four ticks. Only the warm key
        # remains cached, but both reads count until the next epoch.
        exposed[slot].add(old[slot])
        tick += 4
    rows.append(run("focus", focus, 1, focus_deadline, int(action[-1]), action.startswith("clean")))
    tick += 2
    for i, (source, work, deadline) in enumerate(jobs):
        if source not in home or type(work) is not int or work <= 0:
            raise ValueError("expected a positive home-source task")
        slot = home[source]
        rows.append(run(f"q{i}", source, work, deadline, slot, source not in cached[slot]))
    return rows
