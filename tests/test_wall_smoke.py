"""Visibility probes and the report path without assumptions about OS speed."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from cohortguard import wall_smoke
from cohortguard.clock_probe import probes
from cohortguard.temporal import TemporalController
from cohortguard.temporal_audit import AuditError
from cohortguard.wall_clock import Change, Inbox, Offer, Plan, publish_changes


class ProbeTests(unittest.TestCase):
    def test_independent_publishers_during_blocked_change(self):
        inbox = Inbox(lambda: 10)
        busy, release = threading.Event(), threading.Event()

        def apply(source):
            busy.set()
            if not release.wait(5):
                raise TimeoutError("arrival stalled behind permission update")
            return {"allowed": True, "reason": "job_revoked"}

        with ThreadPoolExecutor(max_workers=2) as threads:
            change = threads.submit(inbox.revoke, Change("A", 1), apply)
            try:
                self.assertTrue(busy.wait(5))
                offer = Offer("task", "B", 1, 5, 20)
                threads.submit(inbox.arrive, offer).result(timeout=2)
                before = inbox.view()
            finally:
                release.set()
            change.result(timeout=5)
        self.assertEqual(before.arrived, (offer,))
        self.assertFalse(before.revoked)
        self.assertEqual(inbox.view().revoked, frozenset({"A"}))

    def test_failures_rejections_and_ambiguity_survive_both_delays(self):
        fast, slow = probes()["dispatchers"]
        self.assertEqual(fast["arrivals"], slow["arrivals"])
        self.assertEqual(fast["changes"], slow["changes"])
        self.assertNotEqual(fast["views"], slow["views"])
        self.assertEqual(fast["views"][2]["tick"], 6)
        self.assertIn("rejected", fast["views"][2]["arrived"])
        self.assertEqual(fast["views"][2]["revoked"], [])
        for run in (fast, slow):
            by_id = {r["task_id"]: r for r in run["dispositions"]}
            self.assertEqual(len(by_id), 6)
            self.assertEqual(by_id["race"]["outcome"], "uncertain")
            self.assertEqual(by_id["busy"]["result"], "injected_failure")
            self.assertFalse(by_id["rejected"]["admitted"])
            self.assertEqual(by_id["rejected"]["outcome"], "missed")


@unittest.skipUnless(sys.platform == "linux", "Linux fork worker required")
class ControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.path = Path(temp.name)
        # Gate this test's change on the mixed capture, avoiding a timing race
        # on slow CI machines. The measurement command uses independent timers.
        captured = threading.Event()
        capture = TemporalController.capture_artifact

        def signal_capture(controller, *args):
            decision = capture(controller, *args)
            if args[-1] == "ab":
                captured.set()
            return decision

        def gated_change(plan, inbox, apply):
            if not captured.wait(10):
                raise TimeoutError("no mixed copy")
            publish_changes(plan, inbox, apply)

        plan = Plan(wall_smoke.CONTROL.offers, (Change("A", 0),))
        control = patch.object(wall_smoke, "CONTROL", plan)
        control.start()
        cls.addClassCleanup(control.stop)
        # Synthetic group counters exercise the accounting interface only.
        gauge = dict(wall_smoke.LIMITS, group="fixture")
        gauge.update({"cpu.stat": {"usage_usec": 1, "user_usec": 1, "system_usec": 0},
                      "memory.current": 1, "memory.peak": 2, "pids.current": 1, "pids.peak": 2,
                      "memory.events": dict(low=0, high=0, max=0, oom=0, oom_kill=0)})
        cls.raw = {"plan": plan.manifest(), "before": gauge, "after": deepcopy(gauge)}
        cls.raw["after"]["cpu.stat"]["usage_usec"] = 2
        with patch.object(TemporalController, "capture_artifact", signal_capture), \
                patch.object(wall_smoke, "publish_changes", gated_change):
            wall_smoke._service(cls.path, cls.raw)

    def test_actual_effect_can_be_authorized_but_outside_comparison_window(self):
        result = wall_smoke.reconcile(self.path, self.raw)
        first, repaired, last = result["reports"]
        self.assertEqual(result["audit"]["status"], "ok")
        self.assertLess(first["sequence"], result["changes"]["A"]["sequence"])
        self.assertFalse(first["credited"])
        self.assertEqual(first["relation"], "started_at_or_after_trigger")
        self.assertEqual(repaired["origins"], ["B"])
        self.assertEqual(last["origins"], ["B", "C"])
        self.assertEqual(self.raw["attempts"][1]["decision"]["reason"], "source_revoked")

    def test_inconsistent_observations_cannot_receive_a_score(self):
        for key, index, field, value in (
            ("arrivals", 1, "dispatched_ns", 0), ("admissions", 0, "revoked", ["A"]),
            ("admissions", 1, "revoked", ["unknown"]),
            ("attempts", 0, "returned_ns", self.raw["shutdown_begin_ns"]),
            ("changes", 0, "source", "B"), ("operations", 0, "begin_ns", -1),
            ("operations", 3, "retained_payload_bytes", 0), ("attempts", 0, "returned_ns", 0),
            ("attempts", 1, "artifact_id", "a"), ("attempts", 2, "decision", {}),
        ):
            raw = deepcopy(self.raw)
            raw[key][index][field] = value
            with self.subTest(field=field), self.assertRaises(AuditError):
                wall_smoke.reconcile(self.path, raw)

    def test_oom_kill_without_group_oom_is_still_a_failure(self):
        raw = deepcopy(self.raw)
        raw["after"]["memory.events"]["oom_kill"] = 1
        with self.assertRaisesRegex(AuditError, "out of memory"):
            wall_smoke.reconcile(self.path, raw)
