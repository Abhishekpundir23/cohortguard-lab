"""Injected scheduler views for selection, reuse and eviction rules."""

import unittest

from cohortguard.baseline_policy import Choice, Slot, choose
from cohortguard.deadline import Offer
from cohortguard.wall_clock import Change, Inbox, View


POLICIES = ("reactive", "affinity", "edf")
FIRST = Offer("z", "A", 2, 1, 9)
EMPTY = (None, None)


def slot(sources, used):
    return Slot(frozenset(sources), used)


class SelectionTests(unittest.TestCase):
    def test_injected_arrivals_and_withdrawal_preserve_dispatch_order(self):
        now = 1
        inbox = Inbox(lambda: now)
        inbox.arrive(FIRST)
        initial = inbox.view()
        now = 2
        inbox.arrive(Offer("urgent", "B", 1, 2, 3))
        queued = inbox.view()
        now = 4
        inbox.revoke(Change("A", 4), lambda _: {"allowed": True, "reason": "job_revoked"})
        after = inbox.view()
        for policy in POLICIES:
            self.assertEqual(choose(policy, initial, frozenset(), EMPTY), Choice("z", 0, "start"))
            head = "urgent" if policy == "edf" else "z"
            self.assertEqual(choose(policy, queued, frozenset(), EMPTY), Choice(head, 0, "start"))
            expected = Choice("urgent", 0, "start") if policy == "edf" else Choice("z", None, "withdrawn")
            self.assertEqual(choose(policy, after, frozenset(), EMPTY), expected)
            self.assertEqual(choose(policy, after, frozenset({"z"}), EMPTY),
                             Choice("urgent", 0, "start"))
            self.assertIsNone(choose(policy, after, frozenset({"z", "urgent"}), EMPTY))

    def test_ties_follow_arrival_then_original_index_even_after_deadline(self):
        view = View(12, (FIRST, Offer("a", "B", 1, 1, 9), Offer("0", "C", 1, 2, 9)), frozenset())
        for policy in POLICIES:
            self.assertEqual(choose(policy, view, frozenset(), EMPTY), Choice("z", 0, "start"))
            self.assertEqual(choose(policy, view, frozenset({"z"}), EMPTY), Choice("a", 0, "start"))

    def test_idle_without_ready_work(self):
        for policy in POLICIES:
            for offers in ((), (FIRST,)):
                self.assertIsNone(choose(policy, View(0, offers, frozenset()), frozenset(), EMPTY))

    def test_unknown_policy_or_slot_count_fails(self):
        for policy, slots in (("unknown", EMPTY), ("edf", (None,)), ("reactive", EMPTY + (None,))):
            with self.assertRaises(ValueError):
                choose(policy, View(0, (), frozenset()), frozenset(), slots)


class PlacementTests(unittest.TestCase):
    def check_slot(self, policies, slots, index, action, revoked=""):
        view = View(5, (FIRST,), frozenset(revoked))
        for policy in policies:
            with self.subTest(policy=policy, slots=slots, revoked=revoked):
                self.assertEqual(choose(policy, view, frozenset(), slots), Choice("z", index, action))

    def test_prefer_matching_then_most_recent_then_lower_index(self):
        self.check_slot(POLICIES, (slot("B", 8), slot("A", 2)), 1, "reuse")
        self.check_slot(POLICIES, (slot("A", 2), slot("A", 8)), 1, "reuse")
        self.check_slot(POLICIES, (slot("A", 8), slot("A", 8)), 0, "reuse")
        shared = ("reactive", "edf")
        self.check_slot(shared, (slot("B", 8), slot("AC", 1)), 1, "reuse")
        self.check_slot(shared, (slot("B", 1), slot("C", 8)), 1, "reuse")
        self.check_slot(shared, (slot("B", 8), slot("C", 8)), 0, "reuse")

    def test_affinity_keeps_a_dedicated_generation(self):
        for origins in ("AB", "B", ""):
            # No origins are observed if a new worker's first read was denied.
            slots = (slot(origins, 3), None)
            self.check_slot(("affinity",), slots, 1, "start")
            self.check_slot(("reactive", "edf"), slots, 0, "reuse")
        self.check_slot(("affinity",), (slot("B", 3), slot("C", 2)), 1, "reset")

    def test_revoked_origins_block_reuse_even_for_matching_slots(self):
        self.check_slot(POLICIES, (slot("AB", 9), slot("A", 1)), 1, "reuse", "B")
        self.check_slot(POLICIES, (slot("AB", 9), None), 1, "start", "B")
        self.check_slot(POLICIES, (slot("AB", 9), slot("C", 5)), 1, "reset", "BC")
        self.check_slot(POLICIES, (slot("AB", 5), slot("C", 5)), 0, "reset", "BC")
        self.check_slot(POLICIES, (slot("AB", 5), slot("C", 6)), 0, "reset", "BC")
