"""Compare independent SQLite writers with explicit, nonpreemptive handoff."""

from contextlib import contextmanager
import json
import sqlite3
from threading import Condition, current_thread

from cohortguard.deadline import check
from cohortguard.temporal import TemporalController


def select(waiting, priority):
    """Index of the next ticket. Priority preserves FIFO within each lane."""
    if priority and "grant" in waiting:
        return waiting.index("grant")
    return 0


def equivalence():
    """Explore all reachable owners and wait queues with two synchronous callers."""
    seen = set()
    frontier = [(None, ())]
    transitions = 0
    while frontier:
        owner, waiting = frontier.pop()
        if (owner, waiting) in seen:
            continue
        seen.add((owner, waiting))
        for lane in ("grant", "service"):
            if lane != owner and lane not in waiting:
                frontier.append((lane, ()) if owner is None else (owner, waiting + (lane,)))
                transitions += 1
        if owner is not None:
            transitions += 1
            if waiting:
                head = select(waiting, False)
                check(head == select(waiting, True), "different handoff")
                frontier.append((waiting[head], waiting[:head] + waiting[head + 1:]))
            else:
                frontier.append((None, ()))
    # A third caller could leave both a service and a grant request waiting.
    example = ("service", "grant")
    return dict(states=len(seen), transitions=transitions,
                max_waiters=max(len(q) for _, q in seen),
                third_caller=dict(waiting=list(example), fifo=example[select(example, False)],
                                  priority=example[select(example, True)]))


class Gate:
    """The turn is assigned under the lock, before any waiter is awakened."""

    def __init__(self, mode, now):
        check(mode in ("native", "fifo", "priority"), "unknown admission rule")
        self.mode = mode
        self.now = now
        self.condition = Condition()
        self.owner = None
        self.waiting = []
        self.transactions = []

    @contextmanager
    def turn(self, lane):
        with self.condition:
            tx = dict(ticket=len(self.transactions), lane=lane, arrival=self.now())
            self.transactions.append(tx)
            if self.mode == "native":
                tx["admit"] = tx["arrival"]
            elif self.owner is None:
                self.owner = tx
                tx["admit"] = tx["arrival"]
            else:
                self.waiting.append(tx)
                self.condition.wait_for(lambda: self.owner is tx)
        try:
            yield tx
        finally:
            with self.condition:
                tx["released"] = self.now()
                if self.mode != "native":
                    check(self.owner is tx, "wrong gate owner")
                    if self.waiting:
                        lanes = [item["lane"] for item in self.waiting]
                        self.owner = self.waiting.pop(select(lanes, self.mode == "priority"))
                        self.owner["admit"] = tx["released"]
                        self.condition.notify_all()
                    else:
                        self.owner = None


class TimedController(TemporalController):
    """Mirror the existing transaction lifecycle while timing each stage.

    All authority checks, mutations and ledger writes are inherited. The initial
    schema check takes the normal path before the service clock starts.
    """

    gate = None

    def instrument(self, gate):
        self.service = current_thread()
        self.gate = gate

    @contextmanager
    def _transaction(self):
        if self.gate is None:
            with super()._transaction() as db:
                yield db
            return
        lane = "service" if current_thread() is self.service else "grant"
        with self.gate.turn(lane) as tx:
            db = sqlite3.connect(self.db_path, timeout=20, isolation_level=None)
            db.row_factory = sqlite3.Row
            try:
                db.execute("PRAGMA foreign_keys = ON")
                tx["begin"] = self.clock()
                db.execute("BEGIN IMMEDIATE")
                tx["acquired"] = self.clock()
                yield db
                tx["executed"] = self.clock()
                db.commit()
                tx["committed"] = self.clock()
            except BaseException:
                db.rollback()
                raise
            finally:
                db.close()
                tx["closed"] = self.clock()


if __name__ == "__main__":
    print(json.dumps(equivalence(), indent=2, sort_keys=True))
