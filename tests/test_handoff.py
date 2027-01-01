"""Pending withdrawal, epoch and caller-evidence regression cases."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock

from cohortguard.handoff import HandoffController, Notices
from cohortguard.route_data import make_source
from cohortguard.temporal_audit import AuditError
from scripts.drain_inputs import compact
from scripts.handoff_fixture import execute
from scripts.handoff_inputs import registry
from scripts.handoff_replay import DIGEST
from scripts.handoff_trace import verify_case
from scripts.route_fixture import intake


class HandoffTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.clock = Mock(return_value=5)
        self.store = HandoffController(Path(root.name) / "db", clock=self.clock)
        self.notices = Notices()
        self.pool = [make_source("A", 1)]
        for source in ("A", "DATA", "VX", "DX"):
            self.store.register_job(source, "tenant", "report-store", expires_at=9)
        self.store.start_worker("w")
        self.store.observe_report("w", 1, "A", "X", "V")

    def transfer(self, rule="park", route="V", pool=None):
        return self.store.transfer("w", 1, "A", "X", route,
                                   self.pool if pool is None else pool, self.notices, rule)

    def test_only_selected_reference_crosses(self):
        self.assertIs(self.transfer()[1], self.pool[0].partitions)
        self.assertEqual(self.transfer(route="D"), ("wrong_origins", None, []))
        self.store.start_worker("w")
        self.store.observe_report("w", 2, "A", "X", "D")
        data = self.store.transfer("w", 2, "A", "X", "D", self.pool, self.notices, "park")[1]
        self.assertIs(data, self.pool[0].detail)
        self.assertEqual(self.transfer()[0], "stale_epoch")

    def test_park_and_cancel_do_not_fetch(self):
        self.notices.announce(1, "DATA")
        for rule in ("park", "cancel"):
            self.assertEqual(self.transfer(rule, pool=[]), (rule, None, [1]))
        self.notices.settle(1, "DATA")
        self.assertEqual(self.transfer()[0], "sent")

    def test_distinct_notices_do_not_clear_each_other(self):
        book = self.notices
        self.assertTrue(book.announce(1, "VX"))
        self.assertFalse(book.announce(1, "VX"))
        book.announce(2, "VX")
        book.settle(1, "VX")
        book.settle(1, "VX")
        self.assertFalse(book.announce(1, "VX"))
        self.assertEqual(self.transfer(), ("park", None, [2]))
        with self.assertRaises(ValueError):
            book.announce(2, "DATA")
        with self.assertRaises(ValueError):
            book.settle(2, "DATA")
        self.assertEqual(self.transfer(), ("park", None, [2]))

    def test_bounded_register(self):
        for i in range(1, 17):
            self.notices.announce(i, "A")
        with self.assertRaises(ValueError):
            self.notices.announce(17, "A")
        self.assertEqual(len(self.transfer()[2]), 16)

    def test_settlement_does_not_reauthorize(self):
        self.notices.announce(1, "VX")
        self.assertEqual(self.transfer()[0], "park")
        self.store.revoke_job("VX")
        self.notices.settle(1, "VX")
        for rule in ("recheck", "cancel", "park"):
            self.assertEqual(self.transfer(rule, pool=[]), ("job_revoked", None, []))

    def test_fresh_expiry_at_locked_selection(self):
        self.store._after_grant_check = lambda: setattr(self.clock, "return_value", 9)
        self.assertEqual(self.transfer(pool=[]), ("job_expired", None, []))

    def test_wrong_epoch_or_extra_source(self):
        self.store.observe_read("w", 1, "DX")
        self.assertEqual(self.transfer()[0], "wrong_origins")
        self.store.mark_unknown("w", 1)
        self.assertEqual(self.transfer()[0], "unknown_exposure")
        self.store.retire_worker("w", 1)
        self.assertEqual(self.transfer()[0], "inactive_worker")

    def test_concurrent_notice_between_check_and_selection(self):
        checked, release = Event(), Event()

        def gap():
            checked.set()
            self.assertTrue(release.wait(5))

        self.store._after_grant_check = gap
        with ThreadPoolExecutor(max_workers=1) as executor:
            task = executor.submit(self.transfer)
            try:
                self.assertTrue(checked.wait(5))
                self.notices.announce(1, "VX")
            finally:
                release.set()
            self.assertEqual(task.result(timeout=5), ("park", None, [1]))


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = registry()
        cls.pool = intake(cls.cases[0], small=True)[0]

    def sample(self, scenario, rule="park"):
        spec = next(s for s in self.cases if s["scenario"] == scenario and s["rule"] == rule)
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        path = Path(root.name) / spec["case"]
        execute(path, spec, self.pool, small=True)
        return path, spec

    def test_frozen_orders(self):
        self.assertEqual(sha256("".join(map(compact, self.cases)).encode()).hexdigest(), DIGEST)
        for scenario in {s["scenario"] for s in self.cases}:
            orders = {tuple(s["rule"] for s in self.cases
                            if s["scenario"] == scenario and s["repeat"] == r) for r in range(6)}
            self.assertEqual(len(orders), 6)

    def test_all_barriers(self):
        rows = {}
        for spec in self.cases[:36]:
            key = spec["scenario"], spec["rule"]
            row = verify_case(*self.sample(*key), small=True)
            rows[key] = row
            if spec["rule"] == "park":
                self.assertTrue(row["wait_match"])
        self.assertEqual(rows["between", "park"]["denied_bytes"], 0)
        self.assertGreater(rows["between", "recheck"]["denied_bytes"], 0)
        self.assertEqual(rows["started", "park"]["counts"]["refused"], 1)
        self.assertEqual(rows["aborted", "park"]["replies"][0][:2], [0, 1])
        self.assertEqual(rows["aborted", "cancel"]["replies"][0][:2], [0, 2])
        self.assertEqual(rows["shared", "park"]["allowed"], 0)

    def test_tampered_barrier(self):
        path, spec = self.sample("between")
        file = path / "trace.json"
        trace = json.loads(file.read_text())
        trace["publisher"][0][-2] = trace["request"]
        file.write_text(json.dumps(trace))
        with self.assertRaises(AuditError):
            verify_case(path, spec, small=True)

    def test_inconsistent_decision_or_worker(self):
        path, spec = self.sample("duplicate")
        file = path / "trace.json"
        for change in ("matching", "transfer", "epoch", "lane"):
            trace = json.loads(file.read_text())
            if change == "matching":
                trace["checks"][0][2].append(1)
            elif change == "transfer":
                trace["events"][2][4] = "sent"
            elif change == "epoch":
                trace["events"][-1][2] += 1
            else:
                trace["transactions"][14]["lane"] = "service"
            file.write_text(json.dumps(trace))
            with self.subTest(change=change), self.assertRaises(AuditError):
                verify_case(path, spec, small=True)
