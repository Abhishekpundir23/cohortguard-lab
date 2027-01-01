"""Reconcile serial and atomic observations with fixed deadline order and effects."""

from collections import Counter

from cohortguard.deadline import check
from .drain_replay import _load
from .eviction_replay import _same
from .priced_trace import _Timeline
from .route_inputs import GRANTS
from .route_ledger import verify_ledger


def _atomic_reads(history):
    """One timestamp per atomic ticket after verify_ledger checks all three sources.

    Only fold the timing stream. The shared instant must lie inside the ticket's
    acquired..executed interval, which _Timeline checks for the first read.
    """
    for kind, data in history:
        if kind == "read":
            for _ in range(2):
                other, extra = next(history, (None, None))
                check(other == "read" and _same(extra["checked_at"], data["checked_at"]),
                      "inconsistent atomic read timestamp")
        yield kind, data


def verify_case(directory, spec, small=False):
    trace, db = _load(directory / "trace.json"), directory / "ledger.sqlite"
    check(_same(trace["spec"], spec) and trace["small"] is small
          and _same(trace["disk"], db.stat().st_size), "wrong case, size or ledger")
    request, dispatch = trace["request"], trace["dispatch"]
    check(all(type(t) is int and t > 0 for t in (trace["setup"], request, dispatch, trace["cpu_ns"]))
          and trace["setup"] <= request <= dispatch, "invalid request clock")

    jobs, changes, rule = spec["jobs"], spec["changes"], spec["rule"]
    check(rule in ("serial", "atomic"), "unknown read rule")
    plan = ("VVVVVV", -1)
    order = sorted(range(6), key=lambda i: (jobs[i][2], i))
    attempts = verify_ledger(db, spec, plan, order, small)
    clock = _Timeline(trace, db)
    if rule == "atomic":
        clock.history = _atomic_reads(clock.history)
    counts, builds = Counter(), []
    read_tickets = 0

    def capture(i, kind, route):
        nonlocal read_tickets
        start = clock.now
        clock.take("start", i, kind, route, transactions=("start",))
        origins = ["ABCDEF"[i], "DATA", route + jobs[i][0]]
        before = clock.ticket
        clock.take("reads", origins, transactions=("read",) * (1 if rule == "atomic" else 3))
        read_tickets += clock.ticket - before
        scan = clock.take("compute", i, route)
        clock.take("capture", i, kind, route, transactions=("capture", "retire"))
        builds.append(dict(i=i, kind=kind, route=route, mib=1 if small else jobs[i][1],
                           scan_ns=scan, build_ns=clock.now - start))
        counts[kind] += 1

    clock.take("grants", transactions=("register",) * len(GRANTS))
    check(clock.now <= request, "request precedes grants")
    clock.now = request
    clock.take("choose", *plan)
    for i, route in enumerate(plan[0]):
        capture(i, "original", route)
    withdrawals = [clock.take("revoke", name, transactions=("revoke",)) for name in changes]
    check(clock.now <= dispatch, "premature dispatch")
    clock.take("schedule", order)
    check(clock.now >= dispatch, "invalid dispatch time")

    timely = allowed = 0
    calls, responses = [], []
    for i, kind, route, reason in attempts:
        if kind == "retry":
            capture(i, kind, route)
        success = reason == "committed"
        validation = clock.take("validate", i, kind, route, transactions=(None,))
        attempt = clock.take("attempt", i, kind, route, reason,
                             transactions=("commit" if success else None,))
        calls.append(dict(reason=reason, ns=validation + attempt))
        elapsed = clock.now - request
        responses.append([i, kind, route, reason, elapsed])
        counts[reason] += 1
        if success:
            allowed |= 1 << i
            counts["via_" + kind] += 1
            if elapsed <= jobs[i][2]:
                timely |= 1 << i
    check(len(builds) <= 12 and counts["committed"] == allowed.bit_count(),
          "duplicate effect or capture budget exceeded")
    costs = clock.finish(request, trace["cpu_ns"])
    return dict(case=spec["case"], index=spec["index"], block=spec["block"], repeat=spec["repeat"],
                rule=rule, changes=changes, plan=plan, order=order, allowed=allowed,
                timely=timely, costs_ns=costs, counts=counts, builds=builds, responses=responses,
                calls=calls, withdrawals=withdrawals, disk=trace["disk"],
                tickets=clock.ticket, read_tickets=read_tickets)
