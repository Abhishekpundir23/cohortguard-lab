"""Dispatch choices for a queue with asynchronous grant publication."""

import unittest

from scripts.live_inputs import CHOOSE, COMMIT, INIT, RECORD, REFUSAL, REGEN, REGEN_EXTRA, registry
from scripts.live_oracle import choose, schedule
from scripts.live_policy import Dispatcher, _extend


RULES = ("reserve", "priced", "anchor", "first", "moore")
SLOT = CHOOSE + COMMIT


def queue(*labels):
    return [("X" if i == 0 else None, 1, 4, label) for i, label in enumerate(labels)]


class LivePolicyTests(unittest.TestCase):
    def test_deadline_labels_and_frozen_promises(self):
        dispatcher = Dispatcher(queue(16, 5, 5, 17, 24, 4))
        self.assertEqual(dispatcher.due, (13 * SLOT, 2 * SLOT, 2 * SLOT,
                                         6 * SLOT + REGEN[2], 13 * SLOT + REGEN[2], SLOT))
        self.assertEqual(dispatcher.promised, frozenset((0, 3, 4)))
        with self.assertRaises(ValueError):
            Dispatcher(queue(4, 5, 6, 7, 8, 25))

    def test_nominal_store_labels_do_not_change_dispatch(self):
        jobs = queue(17, 18, 19, 20, 21, 22)
        a = Dispatcher(jobs)
        b = Dispatcher([(aux, p, 1, d) for aux, p, _, d in jobs])
        self.assertEqual((a.promised, a.due), (b.promised, b.due))
        for rule in RULES:
            pending = {0: 0, 1: 0, 3: 1}
            self.assertEqual(a.choose(rule, pending, INIT, {"X"}),
                             b.choose(rule, pending, INIT, {"X"}))
            self.assertEqual(pending, {0: 0, 1: 0, 3: 1})

    def test_one_rebuild_can_change_the_next_choice(self):
        d = Dispatcher(queue(17, 18, 24, 24, 24, 24))
        pending = {0: 1, 1: 0}
        # One pass before a still-live promise. The rebuild and then the
        # promise fit with exactly one scan allowance remaining.
        boundary = d.due[0] - SLOT - REGEN[1] - REGEN_EXTRA[1]
        self.assertEqual(d.choose("reserve", pending, boundary, {"X"}), 0)
        self.assertEqual(d.choose("reserve", pending, boundary + 1, {"X"}), 1)
        self.assertEqual(d.choose("priced", pending, boundary + 1, {"X"}), 0)

    def test_stale_original_pays_for_the_first_dispatch_and_refusal(self):
        d = Dispatcher(queue(17, 18, 24, 24, 24, 24))
        pending = {0: 0, 1: 0}
        boundary = d.due[0] - SLOT - REGEN[1] - CHOOSE - REFUSAL - RECORD
        self.assertEqual(d.choose("priced", pending, boundary, {"X"}), 0)
        self.assertEqual(d.choose("priced", pending, boundary + 1, {"X"}), 1)
        self.assertEqual(d.choose("priced", {0: 1, 1: 0}, boundary + 1, {"X"}), 0)
        self.assertEqual(d.choose("priced", pending, boundary + 1, set()), 0)
        self.assertEqual(d.promised, frozenset(range(6)))

    def test_earlier_commitment_fallback_and_moore_drop(self):
        d = Dispatcher(queue(4, 6, 9, 24, 24, 24))
        pending = {0: 0, 1: 0, 2: 0}
        for rule in RULES:
            choice = d.choose(rule, pending, 2 * SLOT + 1, set())
            self.assertEqual(choice, 1 if rule in ("first", "anchor") else 2)

    def test_empty_selection_still_dispatches_in_deadline_order(self):
        d = Dispatcher(queue(7, 6, 5, 5, 24, 24))
        for rule in RULES:
            self.assertEqual(d.choose(rule, {3: 0, 1: 0, 2: 1}, d.due[5], set()), 2)

    def test_mandatory_slack_caps_the_reserve(self):
        self.assertEqual(_extend([0, 1], 0, [3, 3], [5, 5], [4, 7], 3, True), 3)

    def test_later_scan_cannot_charge_an_earlier_promise(self):
        # All fit with a unit reserve at the promise. The final scan's
        # uncertainty comes after that deadline.
        self.assertEqual(_extend([0, 1, 2], 0, [3, 3, 10], [1, 1, 8], [4, 7, 16], 2, True), 7)

    def test_largest_extension_then_earliest_edf_tie(self):
        for reserve in (True, False):
            self.assertEqual(_extend([2, 0, 1], 0, [1, 1, 2], [0] * 3, [2] * 3, 0, reserve), 3)
            self.assertEqual(_extend([2, 0, 1], 0, [1] * 3, [0] * 3, [2] * 3, 0, reserve), 5)

    def test_development_dispatches_agree_with_independent_oracle(self):
        # Synthetic views on just the eight development bursts, before and
        # after publication. Vary original, removed and retry states.
        checked = 0
        for spec in registry():
            if spec["repeat"] != 0 or spec["position"] != 0:
                continue
            jobs = spec["jobs"]
            dispatcher = Dispatcher(jobs)
            self.assertEqual((dispatcher.due, dispatcher.promised), schedule(jobs))
            changes = spec["changes"]
            for count in range(len(changes) + 1):
                revoked = frozenset(source for source, _ in changes[:count])
                earliest = max(INIT, changes[count - 1][1]) if count else INIT
                times = {earliest, earliest + REGEN[2], max(dispatcher.due) + 1}
                for deadline in dispatcher.due:
                    times.update(t for t in (deadline - SLOT, deadline - SLOT + 1) if t >= earliest)
                for mask, repair in ((63, False), (63, True), (21, False), (42, True)):
                    pending = {i: int(repair and job[0] in revoked) for i, job in enumerate(jobs)
                               if mask & (1 << i) and "ABCDEF"[i] not in revoked}
                    for now in sorted(times):
                        for rule in RULES:
                            self.assertEqual(dispatcher.choose(rule, pending, now, revoked),
                                             choose(rule, jobs, pending, now, revoked),
                                             (spec["index"], rule, pending, now, revoked))
                            checked += 1
        self.assertEqual(checked, 4600)

    def test_invalid_request(self):
        d = Dispatcher(queue(17, 18, 19, 20, 21, 22))
        with self.assertRaises(ValueError):
            d.choose("other", {1: 0}, INIT, set())
        with self.assertRaises(ValueError):
            d.choose("reserve", {}, INIT, set())
