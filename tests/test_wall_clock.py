"""Independent checks of the preregistered clock, information and scoring rules."""

from dataclasses import replace
from itertools import product
import unittest

from cohortguard.deadline import Offer
from cohortguard.temporal_audit import AuditError
from cohortguard.wall_clock import (
    Change, Inbox, Plan, View, bind_changes, matrix, pending_outcome, publish_changes,
    publish_offers, stored_outcome, wait_until,
)


MS = 1_000_000
A = Offer("a", "A", 1, 5, 20)
B = Offer("b", "B", 1, 5, 20)
REVOKED = {"allowed": True, "reason": "job_revoked"}


class ScheduleTests(unittest.TestCase):
    def test_frozen_matrix_and_rotation(self):
        rotations = ("reactive affinity edf", "affinity edf reactive", "edf reactive affinity")
        profiles = ((), (("A", 330),), (("A", 330), ("B", 620)))
        cases = list(matrix())
        self.assertEqual(len(cases), 108)
        blocks = product(range(3), ("exec", "fork"), ("AABBCCAB", "ABCABCAB"), profiles)
        for index, (repeat, engine, order, changes) in enumerate(blocks):
            group = cases[3 * index:3 * index + 3]
            self.assertEqual([c["policy"] for c in group], rotations[repeat].split())
            for case in group:
                self.assertEqual((case["repeat"], case["engine"]), (repeat, engine))
                offers = case["plan"]["offers"]
                self.assertEqual([o["task_id"] for o in offers], [f"r{i}" for i in range(8)])
                self.assertEqual("".join(o["source"] for o in offers), order)
                self.assertEqual([o["work"] for o in offers], [1, 2, 1, 1, 2, 1, 1, 1])
                self.assertEqual([o["arrival"] for o in offers],
                                 [t * MS for t in (0, 0, 90, 180, 270, 360, 450, 540)])
                self.assertEqual([o["deadline"] for o in offers],
                                 [t * MS for t in (420, 650, 390, 600, 710, 580, 910, 860)])
                self.assertEqual([o["input_version"] for o in offers],
                                 [f"report-v1/{source}/4096KiB" for source in order])
                self.assertEqual(case["plan"]["changes"],
                                 [dict(source=s, scheduled_ns=t * MS) for s, t in changes])

    def test_bad_plans(self):
        for offers in ((), (A, A), (replace(A, arrival=True),), (replace(A, deadline=4),),
                       (A, replace(B, arrival=4))):
            with self.subTest(offers=offers), self.assertRaises(AuditError):
                Plan(offers, ())
        for changes in ((Change("C", 1),), (Change("A", -1),), (Change("A", 1.5),),
                        (Change("A", 1), Change("A", 2)), (Change("B", 2), Change("A", 1))):
            with self.subTest(changes=changes), self.assertRaises(AuditError):
                Plan((A, B), changes)

    def test_absolute_wait_handles_early_wakeup_and_oversleep(self):
        now = 0
        wakeups = iter((2, 12, 15))
        requested = []

        def sleep(seconds):
            nonlocal now
            requested.append(seconds)
            now = next(wakeups) * MS

        for target in (5, 10, 15):
            wait_until(lambda: now, target * MS, sleep)
        self.assertEqual(requested, [.005, .003, .003])

    def test_different_futures_have_the_same_view_through_tick_ten(self):
        class FutureEvent(Exception):
            pass

        def wait(now, target):
            if target > now():
                raise FutureEvent

        for source in ("B", "C"):
            future = Offer("next", source, 1, 11, 30)
            plan = Plan((A, B, future), (Change("A", 8), Change(source, 12)))
            inbox = Inbox(lambda: 10)
            with self.assertRaises(FutureEvent):
                publish_offers(plan, inbox, wait)
            with self.assertRaises(FutureEvent):
                publish_changes(plan, inbox, lambda _: REVOKED, wait)
            self.assertEqual(inbox.view(), View(10, (A, B), frozenset({"A"})))

    def test_no_early_or_failed_publication(self):
        inbox = Inbox(lambda: 4)
        with self.assertRaises(AuditError):
            inbox.arrive(A)
        with self.assertRaises(AuditError):
            inbox.revoke(Change("A", 5), lambda _: REVOKED)
        with self.assertRaises(AuditError):
            inbox.revoke(Change("A", 3), lambda _: {"allowed": False})
        self.assertEqual(inbox.view(), View(4, (), frozenset()))


class EvidenceTests(unittest.TestCase):
    def test_bind_the_unique_grant_change_across_unrelated_ledger_events(self):
        plan = Plan((A, B), (Change("A", 10), Change("B", 11)))
        inbox = Inbox(iter((12, 14, 15, 15, 16, 18)).__next__)
        publish_changes(plan, inbox, lambda _: REVOKED, wait=lambda *_: None)
        ledger = [(9, "A"), (16, "B")]
        bound = bind_changes(plan, inbox.changes, ledger)
        self.assertEqual(bound["B"]["sequence"], 16)
        self.assertEqual(bound["B"]["dispatch_lag_ns"], 4)
        self.assertEqual(bound["B"]["return_lag_ns"], 5)
        for invalid in (ledger[:1], [(9, "A"), (16, "A")], [(9, "B"), (16, "A")],
                        [(9, "A"), (9, "B")], [(True, "A"), (16, "B")]):
            with self.subTest(ledger=invalid), self.assertRaises(AuditError):
                bind_changes(plan, inbox.changes, invalid)
        for field, value in (("scheduled_ns", 11.0), ("invoked_ns", 14),
                             ("returned_ns", 14), ("published_ns", 15)):
            with self.subTest(field=field), self.assertRaises(AuditError):
                rows = [inbox.changes[0], dict(inbox.changes[1], **{field: value})]
                bind_changes(plan, rows, ledger)

    def test_only_the_required_grant_can_cancel_pending_work(self):
        for start, end, expected in ((1, 4, "withdrawn_before_arrival"), (6, 19, "canceled"),
                                     (19, 20, "uncertain"), (19, 21, "uncertain"),
                                     (20, 20, "uncertain"), (21, 22, "missed")):
            change = {"A": {"invoked_ns": start, "returned_ns": end}}
            self.assertEqual(pending_outcome(A, change), expected)
            self.assertEqual(pending_outcome(B, change), "missed")

    def test_acknowledgment_deadline_is_inclusive_and_dispute_is_separate(self):
        effect = {"effect_id": "a", "sequence": 2, "status": "authorized"}
        for call, ack, timing in ((10, 20, "on_time"), (10, 21, "late"),
                                  (20, None, "unknown"), (21, None, "missed")):
            row = stored_outcome(A, effect, {"A"}, {}, call, ack)
            self.assertEqual(row["timing"], timing)
            self.assertEqual(row["credited"], timing == "on_time")
        disputed = stored_outcome(A, dict(effect, status="disputed"), {"A"}, {}, 10, 20)
        self.assertEqual(disputed["timing"], "on_time")
        self.assertFalse(disputed["confirmed"] or disputed["credited"])

    def test_delayed_collateral_revocation_cannot_increase_comparable_credit(self):
        effect = {"effect_id": "a", "sequence": 2, "status": "authorized"}
        changes = {"A": dict(scheduled_ns=30, returned_ns=31, sequence=7),
                   "B": dict(scheduled_ns=10, returned_ns=17, sequence=5)}
        for call, ack, expected in ((6, 9, "clear"), (6, 10, "unresolved_at_trigger"),
                                    (6, 19, "unresolved_at_trigger"),
                                    (10, 13, "started_at_or_after_trigger")):
            row = stored_outcome(A, effect, {"A", "B"}, changes, call, ack)
            self.assertEqual(row["first_trigger_ns"], 10)
            self.assertEqual(row["relation"], expected)
            self.assertTrue(row["confirmed"])
            self.assertEqual(row["credited"], expected == "clear")
        self.assertTrue(stored_outcome(A, effect, {"A"}, changes, 10, 19)["credited"])
        missing = stored_outcome(A, effect, {"A", "B"}, changes, 6, None)
        self.assertEqual(missing["relation"], "unresolved_at_trigger")
        self.assertFalse(missing["credited"])
        for sequence, call, ack in ((0, 6, 9), (True, 6, 9), (5, 6, 9), (6, 6, 9),
                                    (2, 18, 19), (2, 4, 9), (2, 7, 6)):
            with self.subTest(sequence=sequence, call=call, ack=ack), self.assertRaises(AuditError):
                stored_outcome(A, dict(effect, sequence=sequence), {"A", "B"}, changes, call, ack)
