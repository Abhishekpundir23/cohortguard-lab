"""Synthetic dispatchers with different delays and one blocked revocation.

Ticks here are an injected test clock. The fake dispatchers deliberately
produce no effects. They test visibility and accounting, never throughput.
"""

from .deadline import Offer, check
from .wall_clock import Change, Inbox, Plan, pending_outcome, publish_changes


PROBE = Plan((
    Offer("busy", "B", 1, 0, 10),
    Offer("earlier", "A", 1, 1, 4),
    Offer("race", "A", 1, 2, 7),
    Offer("later", "A", 1, 3, 9),
    Offer("rejected", "B", 1, 6, 10),
    Offer("withdrawn", "A", 1, 9, 12),
), (Change("A", 4),))


def probe(delay):
    check(delay in (3, 8), "unsupported probe delay")
    now = 0
    inbox = Inbox(lambda: now)
    decisions, views = {}, []
    busy_until = 0

    def advance(tick):
        nonlocal now, busy_until
        now = tick
        for offer in PROBE.offers:
            if offer.arrival == tick:
                inbox.arrive(offer)
        if tick < busy_until or len(decisions) == len(PROBE.offers):
            return
        view = inbox.view()
        visible = [o.task_id for o in view.arrived]
        views.append({"tick": tick, "arrived": visible, "revoked": sorted(view.revoked)})
        for task in visible:
            if task not in decisions:
                rejected = task == "rejected"
                busy_until = tick + (0 if rejected else delay)
                decisions[task] = {"dispatched": tick, "end": busy_until, "admitted": not rejected,
                                   "result": "rejected" if rejected else "injected_failure"}
                break

    def blocked_change(source):
        nonlocal now
        # Model other activity during the call. No publication lock may be held.
        for tick in range(5, 8):
            advance(tick)
        now = 8
        return {"allowed": True, "reason": "job_revoked"}

    for tick in range(5):
        advance(tick)
    now = 5  # the scheduled tick was 4
    publish_changes(PROBE, inbox, blocked_change)
    for tick in range(8, 50):
        advance(tick)
    changes = {change["source"]: change for change in inbox.changes}
    check(set(decisions) == {o.task_id for o in PROBE.offers}, "unaccounted offers")
    rows = [dict(task_id=o.task_id, outcome=pending_outcome(o, changes), **decisions[o.task_id])
            for o in PROBE.offers]
    return {"delay_ticks": delay, "arrivals": inbox.arrivals, "changes": inbox.changes,
            "views": views, "dispositions": rows}


def probes():
    fast, slow = probe(3), probe(8)
    for key in ("arrivals", "changes"):
        check(fast[key] == slow[key], "service speed changed external events")
    for result in (fast, slow):
        for view in result["views"]:
            tick = view["tick"]
            check(view["arrived"] == [o.task_id for o in PROBE.offers if o.arrival <= tick]
                  and view["revoked"] == (["A"] if tick >= 8 else []), "incorrect visibility")
        check([o["outcome"] for o in result["dispositions"]] ==
              ["missed", "missed", "uncertain", "canceled", "missed", "withdrawn_before_arrival"],
              "wrong pending outcomes")
    return {"clock": "synthetic ticks, all operations deliberately unserved",
            "plan": PROBE.manifest(), "dispatchers": [fast, slow]}
