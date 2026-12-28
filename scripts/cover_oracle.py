"""Single-event reference for report outcomes with a withdrawal at any tested tick."""


def simulate(names, old, jobs, focus_deadline, action, change=None):
    """Return (task, disposition, acknowledgment, timely, repaired) for each offer.

    One run follows one event. For a single withdrawal, each epoch needs
    just two flags: whether it holds its home and whether it saw that source.
    The clock advances between observable operations. A withdrawal at the
    same tick as a read or release takes effect first.
    """
    a, b, e, focus = names
    homes = (a, b, e)
    if len(set(names)) != 4 or tuple(old) not in ((b, e, a), (e, a, b)):
        raise ValueError("invalid home rotation")
    if action not in ("mix0", "mix1", "mix2", "clean0", "clean1", "clean2"):
        raise ValueError("invalid action")
    if type(focus_deadline) is not int:
        raise ValueError("invalid focus deadline")
    if change is None:
        lost, at = None, float("inf")
    else:
        lost, at = change
        if lost not in names or type(at) is not int or not 25 <= at <= 45:
            raise ValueError("invalid withdrawal")

    # Warm, scan and evict the other input on each worker, then refresh
    # all three homes. No tested event can precede the decision at 24.
    rows = []
    linked = []
    hot = [True] * 3
    tick = 0
    for i, home in enumerate(homes):
        tick += 1 + 2 + 1
        rows.append((f"warm{i}", "stored", tick, True, False))
        tick += 2 + 1
        linked.append(lost == home or lost == old[i])
    tick += 3

    deadline = focus_deadline
    for index in range(-1, len(jobs)):
        if index == -1:
            task, source, work = "focus", focus, 1
            slot = int(action[-1])
            reset = action.startswith("clean")
        else:
            if index == 0:
                tick += 2  # bookkeeping after focus, including a refusal
            task = f"q{index}"
            source, work, due = jobs[index]
            if type(work) is not int or work < 1 or type(due) is not int or due < deadline:
                raise ValueError("invalid work or deadline order")
            deadline = due
            slot = homes.index(source)
            reset = not hot[slot]

        if tick >= at and source == lost:
            rows.append((task, "withdrawn", None, False, False))
            continue
        if reset or (tick >= at and linked[slot]):
            tick += 1
            hot[slot] = linked[slot] = False
        if tick >= at and source == lost:
            rows.append((task, "read_revoked", None, False, False))
            continue

        if index == -1 or not hot[slot]:
            tick += 2
        if index >= 0:
            hot[slot] = True
        tick += work
        linked[slot] |= source == lost
        if tick >= at and source == lost:
            rows.append((task, "required_revoked", None, False, False))
            continue
        repair = tick >= at and linked[slot]
        if repair:
            # The only change has already occurred and the required source
            # survived. Retire, reload and repeat all passes exactly once.
            tick += 1 + 2 + work
            linked[slot] = False
            hot[slot] = index >= 0
        rows.append((task, "stored", tick, tick <= deadline, repair))
    return rows
