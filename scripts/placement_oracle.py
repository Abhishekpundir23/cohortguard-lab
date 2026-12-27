"""Independent tick simulation for a fixed placement and one possible withdrawal."""


def simulate(names, jobs, focus_deadline, action, change=None):
    """Return (task, disposition, acknowledgment, credit, repair) for each offer.

    The caller fixes the placement and supplies the suffix in EDF order. Each
    job is (source, work, absolute deadline). A withdrawal wins all clock ties.
    """
    left, right, focus = names
    if len(set(names)) != 3 or action not in ("mix0", "mix1", "clean0", "clean1"):
        raise ValueError("expected distinct generations and a fixed placement")
    if change is not None and (change[0] not in names or change[1] not in (10, 13, 15)):
        raise ValueError("unknown withdrawal")
    home = {left: 0, right: 1}
    slots = [set(), set()]
    tick = 0

    def revoked():
        return change[0] if change is not None and tick >= change[1] else None

    def run(task, source, work, deadline, index, fresh):
        nonlocal tick
        origins = slots[index]
        if source == revoked():
            return task, "withdrawn", None, False, False
        for repair in (False, True):
            if fresh or repair or revoked() in origins:
                tick += 1  # Startup or retirement and reset.
                origins.clear()
            if source == revoked():
                return task, "read_revoked", None, False, repair
            if source not in origins:
                origins.add(source)
                tick += 2
            tick += work
            if source == revoked():
                return task, "required_revoked", None, False, repair
            if revoked() not in origins:
                return task, "stored", tick, tick <= deadline, repair
            # Only a collateral denial may retry, on this same slot.
        raise AssertionError("unexpected collateral denial in a clean slot")

    rows = [run("warm0", left, 1, 4, 0, True), run("warm1", right, 1, 8, 1, True)]
    rows.append(run("focus", focus, 1, focus_deadline, int(action[-1]), action.startswith("clean")))
    tick += 2  # Record the focus disposition before dispatching the suffix.
    for i, (source, work, deadline) in enumerate(jobs):
        if source not in home or type(work) is not int or work <= 0:
            raise ValueError("expected a positive home-source task")
        slot = home[source]
        rows.append(run(f"q{i}", source, work, deadline, slot, source not in slots[slot]))
    return rows
