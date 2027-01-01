"""Regression tests for the report observation boundary and paired replay."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from cohortguard.readset import ReadSetController
from cohortguard.temporal_audit import AuditError, audit_snapshot
from scripts.drain_inputs import compact
from scripts.readset_boundaries import generate, verify
from scripts.readset_fixture import ReportBroker, execute
from scripts.readset_inputs import SOURCES, boundaries, registry
from scripts.readset_replay import DIGEST, variation, verify_pair
from scripts.route_fixture import intake


class ObservationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "ledger.sqlite"
        self.clock = Mock(return_value=5)
        self.store = ReadSetController(self.path, clock=self.clock)
        self.worker = ("w", self.store.start_worker("w"))

    def grants(self, omit=None):
        for name in SOURCES:
            if name != omit:
                self.store.register_job(name, "t", "store", expires_at=9 if name == "VX" else None)

    def observe(self):
        return self.store.observe_report(*self.worker, "A", "X", "V")

    def snapshot(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("BEGIN")
            self.assertEqual(audit_snapshot(db)["status"], "ok")
            return ([json.loads(r) for r, in db.execute(
                "SELECT data FROM authority_events WHERE kind='read' ORDER BY sequence")],
                {s for s, in db.execute("SELECT source_job_id FROM exposures")})

    def test_one_sample_and_separate_origins(self):
        self.grants()
        self.clock.reset_mock()
        self.assertTrue(self.observe()["allowed"])
        self.clock.assert_called_once_with()
        reads, exposures = self.snapshot()
        self.assertEqual([r["job_id"] for r in reads], list(SOURCES))
        self.assertEqual([r["checked_at"] for r in reads], [5] * 3)
        self.assertEqual(exposures, set(SOURCES))

    def test_missing_then_revoked_last_grant(self):
        self.grants(omit="VX")
        self.assertEqual(self.observe()["reason"], "unknown_job")
        self.store.register_job("VX", "t", "store")
        self.store.revoke_job("VX")
        self.assertEqual(self.observe()["reason"], "job_revoked")
        self.assertEqual(self.snapshot(), ([], set()))

    def test_expiry_at_observation(self):
        self.grants()
        self.clock.return_value = 9
        self.assertEqual(self.observe()["reason"], "job_expired")
        self.assertEqual(self.snapshot(), ([], set()))

    def test_expiry_after_observation_still_blocks_release(self):
        self.grants()
        self.assertTrue(self.observe()["allowed"])
        self.assertTrue(self.store.capture_artifact(*self.worker, "A", b"result", "item")["allowed"])
        self.clock.return_value = 9
        self.assertEqual(self.store.commit_artifact("item", "store", "out")["reason"],
                         "source_expired")
        self.snapshot()

    def test_epoch_binding(self):
        self.grants()
        self.store.retire_worker(*self.worker)
        self.assertEqual(self.observe()["reason"], "inactive_worker")
        self.store.start_worker("w")
        self.assertEqual(self.observe()["reason"], "stale_epoch")
        self.assertEqual(self.store.observe_report("v", 1, "A", "X", "V")["reason"], "unknown_worker")
        self.assertEqual(self.snapshot(), ([], set()))

    def test_incomplete_recipe_and_malformed_inputs(self):
        self.grants()
        for args in [("AB", "X", "V"), ("A", "XY", "D"), ("A", "", "V"),
                     ("G", "X", "D"), ("A", "X", "VX"), ("A", "X", None)]:
            with self.subTest(args=args), self.assertRaises((ValueError, TypeError)):
                self.store.observe_report(*self.worker, *args)
        with self.assertRaises(TypeError):
            self.store.observe_report("w", True, "A", "X", "V")
        self.assertEqual(self.snapshot(), ([], set()))

    def test_repeat_never_narrows_authority(self):
        self.grants()
        self.store.register_job("prior", "t", "store")
        self.store.observe_read(*self.worker, "prior")
        self.assertTrue(self.observe()["allowed"])
        self.assertTrue(self.observe()["allowed"])
        reads, exposures = self.snapshot()
        self.assertEqual(len(reads), 7)
        self.assertEqual(exposures, {*SOURCES, "prior"})
        self.store.capture_artifact(*self.worker, "A", b"result", "item")
        self.store.revoke_job("prior")
        self.assertEqual(self.store.commit_artifact("item", "store", "out")["reason"],
                         "source_revoked")
        self.snapshot()

    def test_unknown_is_sticky(self):
        self.grants()
        self.store.mark_unknown(*self.worker)
        self.assertTrue(self.observe()["allowed"])
        result = self.store.capture_artifact(*self.worker, "A", b"private", "item")
        self.assertEqual(result["reason"], "unknown_exposure")

    def test_rollback_restores_prior_history_at_each_append(self):
        self.grants()
        self.store.register_job("prior", "t", "store")
        self.store.observe_read(*self.worker, "prior")
        before = self.snapshot()
        record = self.store._record
        for stop in SOURCES:
            def interrupted(db, kind, **data):
                seq = record(db, kind, **data)
                if kind == "read" and data["job_id"] == stop:
                    raise RuntimeError("interrupted")
                return seq

            with patch.object(self.store, "_record", interrupted), self.assertRaises(RuntimeError):
                self.observe()
            self.assertEqual(self.snapshot(), before)
        self.assertTrue(self.observe()["allowed"])


class FixtureTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_no_report_handoff_on_refusal(self):
        class Pool:
            def __getitem__(self, index):
                raise AssertionError("input accessed after refusal")

        for rule in ("serial", "atomic"):
            broker = ReportBroker(self.folder / rule, registry()[0]["jobs"], Pool(), rule)
            broker.publish(["VX"])
            with self.assertRaisesRegex(AuditError, "unauthorized input"):
                broker.capture(0, "original", "V")

    def test_registries_frozen(self):
        for cases, digest in ((registry(), DIGEST), (boundaries(),
                "a647136afef476c2bac352739b138446c3c17de21736cd9a7beb5c1a1d080651")):
            self.assertEqual(sha256("".join(map(compact, cases)).encode()).hexdigest(), digest)

    def test_all_interleavings_and_changed_probe(self):
        root = self.folder / "cases"
        generate(root)
        summary = verify(root)
        self.assertEqual((summary["cases"], summary["effects"]), (30, 0))
        self.assertEqual((summary["atomic"]["prefixes"], summary["atomic"]["busy_probes"]), (0, 6))
        self.assertEqual(summary["serial"]["prefixes"], 5)
        trace = root / "atomic-second-A" / "trace.json"
        record = json.loads(trace.read_text())
        record["probe"]["reader"]["reads"].append("A")
        trace.write_text(json.dumps(record))
        with self.assertRaises(AuditError):
            verify(root)

    def test_retries_and_mutated_ticket(self):
        pair = registry()[2:4]
        pool = intake(pair[0], small=True)[0]
        for spec in pair:
            execute(self.folder / spec["case"], spec, pool, small=True)
        rows = verify_pair(self.folder, pair, small=True)
        self.assertTrue(all(row["counts"]["retry"] == 3 for row in rows))
        self.assertEqual(sorted(row["read_tickets"] for row in rows), [9, 27])
        trace = self.folder / next(s["case"] for s in pair if s["rule"] == "atomic") / "trace.json"
        record = json.loads(trace.read_text())
        record["transactions"].pop(12)
        trace.write_text(json.dumps(record))
        with self.assertRaises(AuditError):
            verify_pair(self.folder, pair, small=True)

    def test_midpoint_and_outlier_attribution(self):
        sample = [dict(repeat=i, case=str(i), costs_ns=dict(wall=t, reads=t - 10, start=10))
                  for i, t in enumerate((94, 100, 100, 101, 101, 106))]
        spread, outliers = variation({("unchanged", "atomic", 0, ()): sample})
        self.assertEqual(spread["unchanged"]["atomic"], 64677)
        self.assertEqual([row["twice_delta_ns"]["reads"] for row in outliers], [-13])
