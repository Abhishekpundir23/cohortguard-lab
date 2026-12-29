"""Real tiny ledgers with injected clock boundaries and a live publisher."""

from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cohortguard.report_fixture import compute_report
from cohortguard.temporal import TemporalController
from cohortguard.temporal_audit import AuditError, audit_snapshot
from cohortguard.wall_clock import Change, Inbox
from scripts.drain_fixture import Store
from scripts.drain_inputs import TARGETS, compact
from scripts.live_fixture import attempt, batch, execute
from scripts.live_inputs import INDICES, RULES, registry
from scripts.live_replay import DIGEST, credit, verify_case


class RegistryTests(unittest.TestCase):
    def test_rotation_and_digest(self):
        cases = registry()
        self.assertEqual(sha256("".join(map(compact, cases)).encode()).hexdigest(), DIGEST)
        self.assertEqual(len(cases), 205)
        self.assertEqual(sum(s["warmup"] for s in cases), 5)
        self.assertEqual({s["index"] for s in cases}, {0, 1, 2, 3, 4, 5, 9, 10})
        for index in INDICES:
            for rule in RULES:
                arm = [s for s in cases[5:] if s["index"] == index and s["rule"] == rule]
                for key in ("repeat", "position"):
                    self.assertEqual(sorted(s[key] for s in arm), list(range(5)))

    def test_stop_on_failed_verification(self):
        with TemporaryDirectory() as d, patch("scripts.live_replay.verify_case",
                                             side_effect=AuditError("stop")) as audit:
            root = Path(d) / "run"
            with self.assertRaises(AuditError):
                batch(root, 1)
            audit.assert_called_once()
            self.assertTrue((root / "case-000" / "trace.json").exists())
            self.assertFalse((root / "case-001").exists())
            failure, = json.loads((root / "failures.json").read_text())
            self.assertEqual(failure["completed"], 0)
            self.assertEqual(len(failure["remaining"]), 205)
            with self.assertRaises(FileExistsError):
                batch(root, 1)

    def test_deadline_tie_and_trigger_tie_differ(self):
        self.assertTrue(credit(10, 10, ("A",), {"X": 10}))
        self.assertFalse(credit(11, 10, ("A",), {}))
        self.assertFalse(credit(10, 10, ("A", "X"), {"X": 10}))
        self.assertTrue(credit(9, 10, ("A", "X"), {"X": 10}))


class ChangeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.spec = registry()[0]
        self.store = Store(self.path, self.spec, 1)
        self.tick = 1
        self.now = lambda: self.tick
        self.controller = TemporalController(self.path / "ledger.sqlite", clock=self.now)
        self.calls, self.refusals = [], []
        self.i = next(i for i, job in enumerate(self.spec["jobs"]) if job[0] == "X")
        self.target = TARGETS[self.i]

    def serve(self, retry):
        return attempt(self.controller, self.store.pool, self.store.jobs, self.i, retry,
                       self.now, self.calls, self.refusals)

    def test_publication_follows_return_and_authority_can_change_earlier(self):
        times = iter([1, 2, 3, 4, 7, 8])
        inbox = Inbox(lambda: next(times))

        def apply(source):
            self.assertEqual(inbox.view().revoked, frozenset())
            result = self.controller.revoke_job(source)
            self.assertEqual(inbox.view().revoked, frozenset())
            self.assertEqual(self.serve(0), "source_revoked")
            return result

        inbox.revoke(Change("X", 1), apply)
        self.assertEqual(inbox.changes, [dict(source="X", scheduled_ns=1, invoked_ns=1,
                                             returned_ns=4, published_ns=7)])
        self.assertEqual(inbox.view().revoked, frozenset({"X"}))
        self.assertEqual(self.serve(1), "committed")

    def test_target_withdrawn_inside_scan(self):
        self.controller.revoke_job("X")
        self.assertEqual(self.serve(0), "source_revoked")
        self.calls.clear()

        def scan(data, passes):
            self.tick += 1
            self.controller.revoke_job(self.target)
            self.tick += 1
            return compute_report(data, passes)

        with patch("scripts.live_fixture.compute_report", scan):
            self.assertEqual(self.serve(1), "source_revoked")
        self.assertEqual([x[0] for x in self.calls],
                         ["start", "read", "scan", "capture", "retire", "store", "record"])
        self.assertEqual(self.calls[2][1:3], [1, 3])
        with closing(sqlite3.connect(self.path / "ledger.sqlite")) as db:
            db.execute("BEGIN")
            self.assertEqual(audit_snapshot(db)["status"], "ok")
            self.assertEqual(db.execute("SELECT count(*) FROM effects").fetchone()[0], 0)

    def test_target_withdrawn_before_retry_read(self):
        self.controller.revoke_job("X")
        self.assertEqual(self.serve(0), "source_revoked")
        self.controller.revoke_job(self.target)
        self.calls.clear()
        self.assertIsNone(self.serve(1))
        self.assertEqual([x[0] for x in self.calls], ["start", "read", "retire"])
        self.assertEqual(self.calls[1][-1], "revoked")


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "case"
        self.spec = registry()[0]
        execute(self.path, self.spec, 1)
        self.file = self.path / "trace.json"
        self.trace = json.loads(self.file.read_text())

    def reject(self, trace):
        self.file.write_text(json.dumps(trace))
        with self.assertRaises(AuditError):
            verify_case(self.path, self.spec, 1)

    def test_all_six_originals(self):
        row = verify_case(self.path, self.spec, 1)
        self.assertEqual(row["stored"], list(range(6)))
        self.assertEqual((row["denied"], row["overlaps"], row["label2"]), (0, 0, 2))

    def test_unpublished_view_and_duplicate_decision(self):
        changed = deepcopy(self.trace)
        changed["views"][0][1].append("Y")
        self.reject(changed)
        self.reject(dict(self.trace, views=self.trace["views"] + self.trace["views"][-1:]))

    def test_observation_outside_store(self):
        changed = deepcopy(self.trace)
        call = changed["actions"][0]["calls"][0]
        call[1:3] = [0, 0]
        self.reject(changed)

    def test_changed_promise_deadline_or_control(self):
        self.reject(dict(self.trace, promised=[]))
        self.reject(dict(self.trace, due=[0] * 6))
        changed = deepcopy(self.trace)
        changed["actions"][0]["i"] = (changed["actions"][0]["i"] + 1) % 6
        self.reject(changed)

    def test_denial_is_not_an_effect(self):
        changed = deepcopy(self.trace)
        changed["actions"][0]["calls"][0][-1] = "source_revoked"
        self.reject(changed)
        self.reject(dict(self.trace, refusals=[["q0-0", 0, "source_revoked"]]))

    def test_a_caller_record_cannot_replace_the_ledger(self):
        db = sqlite3.connect(self.path / "ledger.sqlite")
        self.addCleanup(db.close)
        with db:
            db.execute("DELETE FROM authority_events WHERE kind='commit'")
        with self.assertRaises(AuditError):
            verify_case(self.path, self.spec, 1)
