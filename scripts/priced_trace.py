"""Reconcile independent route decisions with FIFO transactions and caller times.

The caller supplies a plan and dispatch order reconstructed from the frozen
inputs. The ledger supplies the authorized effects, including any late ones.
"""

from collections import Counter

from cohortguard.deadline import check
from .drain_replay import _load
from .eviction_replay import _same
from .route_inputs import GRANTS
from .route_ledger import verify_ledger
from .route_replay import STAGES, _authority_times


class _Timeline:
    def __init__(self, trace, db):
        self.events = trace["events"]
        self.transactions = trace["transactions"]
        self.history = _authority_times(db)
        self.ticket = self.mark = 0
        self.now = trace["setup"]
        self.costs = Counter()

    def take(self, stage, *fields, transactions=()):
        """Check the expected operation and return the elapsed nanoseconds."""
        check(self.mark < len(self.events), f"missing {stage}")
        event = self.events[self.mark]
        check(event and _same(event[:-1], [stage, *fields]), f"wrong {stage}")
        self.mark += 1
        end, cursor = event[-1], self.now
        check(type(end) is int and end >= cursor, "timestamp regression")
        for kind in transactions:
            check(self.ticket < len(self.transactions), "missing transaction")
            tx = self.transactions[self.ticket]
            check(_same(tx["ticket"], self.ticket) and tx["lane"] == "service", "wrong ticket")
            self.ticket += 1
            span = [cursor, *(tx[key] for key in STAGES), end]
            check(all(type(t) is int for t in span) and span == sorted(span)
                  and tx["admit"] == tx["arrival"], "invalid FIFO interval")
            cursor = tx["released"]
            if kind is None:  # Inspections and refusals leave no authority event.
                continue
            actual, data = next(self.history, (None, None))
            check(actual == kind, "mutation sequence mismatch")
            if kind in ("read", "capture", "commit"):
                stamp = data["captured_at" if kind == "capture" else "checked_at"]
                check(tx["acquired"] <= stamp <= tx["executed"], "authority timestamp mismatch")

        duration = end - self.now
        self.costs[stage] += duration
        self.now = end
        return duration

    def finish(self, request, cpu):
        check(self.ticket == len(self.transactions) and self.mark == len(self.events)
              and next(self.history, None) is None, "unexpected trailing evidence")
        wall = self.now - request
        check(sum(self.costs.values()) - self.costs["grants"] == wall, "unaccounted elapsed time")
        return Counter(self.costs, wall=wall, cpu=cpu)


def verify_trace(directory, spec, plan, order, small=False):
    trace, db = _load(directory / "trace.json"), directory / "ledger.sqlite"
    check(_same(trace["spec"], spec) and trace["small"] is small
          and _same(trace["disk"], db.stat().st_size), "wrong case, size or ledger")
    request, dispatch = trace["request"], trace["dispatch"]
    check(all(type(t) is int and t > 0 for t in (trace["setup"], request, dispatch, trace["cpu_ns"]))
          and trace["setup"] <= request <= dispatch, "invalid request clock")
    attempts = verify_ledger(db, spec, plan, order, small)
    clock = _Timeline(trace, db)
    jobs, changes = spec["jobs"], spec["changes"]
    routes, spare = plan
    counts, builds = Counter(), []

    def capture(i, kind, route):
        start = clock.now
        clock.take("start", i, kind, route, transactions=("start",))
        for source in ("ABCDEF"[i], "DATA", route + jobs[i][0]):
            clock.take("read", source, transactions=("read",))
        scan = clock.take("compute", i, route)
        clock.take("capture", i, kind, route, transactions=("capture", "retire"))
        builds.append(dict(i=i, kind=kind, route=route, mib=1 if small else jobs[i][1],
                           scan_ns=scan, build_ns=clock.now - start))
        counts[kind] += 1

    clock.take("grants", transactions=("register",) * len(GRANTS))
    check(clock.now <= request, "request precedes grants")
    clock.now = request
    clock.take("choose", *plan)
    for i, route in enumerate(routes):
        capture(i, "original", route)
    if spare >= 0:
        capture(spare, "spare", "D" if routes[spare] == "V" else "V")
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
                rule=spec["rule"], changes=changes, plan=plan, order=order, allowed=allowed,
                timely=timely, costs_ns=costs, counts=counts, builds=builds, responses=responses,
                calls=calls, withdrawals=withdrawals, disk=trace["disk"])
