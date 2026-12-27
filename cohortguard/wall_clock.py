"""Independent arrival and permission clocks for the report experiment.

The broker owns the plan and both publishers. Only a View goes to a policy.
Times are integer nanoseconds relative to a common monotonic origin.
"""

from dataclasses import asdict, dataclass
from threading import Lock
import time

from .deadline import Offer, check


MS = 1_000_000
STATE_KIB = 4096
ORDERS = ("AABBCCAB", "ABCABCAB")
PROFILES = ((), (("A", 330),), (("A", 330), ("B", 620)))
POLICIES = ("reactive", "affinity", "edf")


@dataclass(frozen=True)
class Change:
    source: str
    scheduled_ns: int


@dataclass(frozen=True)
class Plan:
    offers: tuple[Offer, ...]
    changes: tuple[Change, ...]

    def __post_init__(self):
        check(type(self.offers) is tuple and type(self.changes) is tuple, "immutable plan required")
        check(len({o.task_id for o in self.offers}) == len(self.offers) > 0, "duplicate or empty offers")
        check(all(type(o.arrival) is type(o.deadline) is int and 0 <= o.arrival <= o.deadline
                  for o in self.offers), "invalid offer time")
        check(all(type(c.scheduled_ns) is int and c.scheduled_ns >= 0 for c in self.changes),
              "invalid change time")
        check(len({c.source for c in self.changes}) == len(self.changes), "repeated revocation")
        check({c.source for c in self.changes} <= {o.source for o in self.offers}, "unknown source")
        for times in ([o.arrival for o in self.offers], [c.scheduled_ns for c in self.changes]):
            check(times == sorted(times), "unsorted events")

    def manifest(self):
        return {"offers": [o.recipe(STATE_KIB) for o in self.offers],
                "changes": [asdict(c) for c in self.changes]}


def baseline_plan(order, profile):
    check(order in ORDERS and profile in PROFILES, "unregistered workload")
    arrivals = (0, 0, 90, 180, 270, 360, 450, 540)
    budgets = (420, 650, 300, 420, 440, 220, 460, 320)
    passes = (1, 2, 1, 1, 2, 1, 1, 1)
    offers = tuple(Offer(f"r{i}", source, passes[i], arrivals[i] * MS,
                         (arrivals[i] + budgets[i]) * MS) for i, source in enumerate(order))
    return Plan(offers, tuple(Change(source, tick * MS) for source, tick in profile))


def matrix():
    """Yield the evaluator's case manifest. Nothing here is a policy input."""
    for repeat in range(3):
        for engine in ("exec", "fork"):
            for order in ORDERS:
                for profile in PROFILES:
                    plan = baseline_plan(order, profile)
                    for policy in POLICIES[repeat:] + POLICIES[:repeat]:
                        yield {"repeat": repeat, "engine": engine, "policy": policy,
                               "plan": plan.manifest()}


@dataclass(frozen=True)
class View:
    now_ns: int
    arrived: tuple[Offer, ...]
    revoked: frozenset[str]


class Inbox:
    """Serialize publication, never database I/O or report execution."""

    def __init__(self, now):
        self.now = now
        self._lock = Lock()
        self._offers = []
        self.arrivals = []
        self.changes = []

    def arrive(self, offer):
        with self._lock:
            dispatched = self.now()
            check(dispatched >= offer.arrival, "early arrival")
            self._offers.append(offer)
            self.arrivals.append({"task_id": offer.task_id, "scheduled_ns": offer.arrival,
                                  "dispatched_ns": dispatched})

    def revoke(self, change, apply):
        invoked = self.now()
        check(invoked >= change.scheduled_ns, "early revocation")
        decision = apply(change.source)
        returned = self.now()
        check(decision["allowed"] and decision["reason"] == "job_revoked", "revocation failed")
        with self._lock:
            published = self.now()
            check(invoked <= returned <= published, "revocation clock regression")
            self.changes.append(dict(asdict(change), invoked_ns=invoked, returned_ns=returned,
                                     published_ns=published))

    def view(self):
        with self._lock:
            return View(self.now(), tuple(self._offers), frozenset(c["source"] for c in self.changes))


def wait_until(now, target, sleep=time.sleep):
    """Use absolute offsets, so oversleep on one event cannot shift the plan."""
    while (remaining := target - now()) > 0:
        sleep(remaining / 1_000_000_000)


def publish_offers(plan, inbox, wait=wait_until):
    for offer in plan.offers:
        wait(inbox.now, offer.arrival)
        inbox.arrive(offer)


def publish_changes(plan, inbox, apply, wait=wait_until):
    for change in plan.changes:
        wait(inbox.now, change.scheduled_ns)
        inbox.revoke(change, apply)


def bind_changes(plan, changes, ledger_revocations):
    """Join a permanent revocation by generation, never by the latest global sequence."""
    check(len(changes) == len(plan.changes) == len(ledger_revocations), "missing change")
    bound = {}
    previous_return = previous_sequence = 0
    for change, row, (sequence, source) in zip(plan.changes, changes, ledger_revocations):
        check(type(sequence) is int and type(row["scheduled_ns"]) is int
              and source == change.source == row["source"]
              and change.scheduled_ns == row["scheduled_ns"], "wrong revocation")
        check(all(type(row[key]) is int for key in ("invoked_ns", "returned_ns", "published_ns"))
              and max(change.scheduled_ns, previous_return) <= row["invoked_ns"]
              <= row["returned_ns"] <= row["published_ns"]
              and sequence > previous_sequence, "inconsistent change history")
        bound[source] = dict(row, sequence=sequence,
                             dispatch_lag_ns=row["invoked_ns"] - change.scheduled_ns,
                             return_lag_ns=row["returned_ns"] - change.scheduled_ns)
        previous_return, previous_sequence = row["published_ns"], sequence
    return bound


def pending_outcome(offer, changes):
    """A physical clock tie does not resolve the order of two operations."""
    change = changes.get(offer.source)
    if change is None or change["invoked_ns"] > offer.deadline:
        return "missed"
    if change["returned_ns"] < offer.arrival:
        return "withdrawn_before_arrival"
    if change["returned_ns"] < offer.deadline:
        return "canceled"
    return "uncertain"


def stored_outcome(offer, effect, origins, changes, invoked_ns, ack_ns):
    """Separate ledger authority, delivery timing and the fixed policy schedule."""
    check(offer.source in origins and effect["effect_id"] == offer.task_id
          and type(effect["sequence"]) is int and effect["sequence"] > 0, "wrong recipe")
    check(type(invoked_ns) is int and invoked_ns >= offer.arrival, "call before arrival")
    check(ack_ns is None or type(ack_ns) is int and ack_ns >= invoked_ns, "invalid acknowledgment")
    relevant = [changes[source] for source in origins if source in changes]
    for change in relevant:
        check(effect["sequence"] < change["sequence"] and invoked_ns <= change["returned_ns"],
              "release contradicts revocation")
    boundary = min((change["scheduled_ns"] for change in relevant), default=None)
    if ack_ns is None:
        timing = "missed" if invoked_ns > offer.deadline else "unknown"
    else:
        timing = "on_time" if ack_ns <= offer.deadline else "late"
    if boundary is None or (ack_ns is not None and ack_ns < boundary):
        relation = "clear"
    elif invoked_ns >= boundary:
        relation = "started_at_or_after_trigger"
    else:
        relation = "unresolved_at_trigger"
    confirmed = timing == "on_time" and effect["status"] == "authorized"
    return {"timing": timing, "confirmed": confirmed, "first_trigger_ns": boundary,
            "relation": relation, "credited": confirmed and relation == "clear"}
