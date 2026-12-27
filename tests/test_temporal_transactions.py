"""Atomic history, recovery and competing writers on real SQLite files."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest

from cohortguard.core import ReleaseController
from cohortguard.escrow import EscrowController
from cohortguard.temporal import TemporalController


class TemporalTransactionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "history.sqlite"
        self.controller = TemporalController(self.path, clock=lambda: 10)
        self.controller.register_job("A1", "tenant", "sink")
        self.epoch = self.controller.start_worker("worker")
        self.capture("A1", "original", self.epoch)

    def capture(self, job, artifact, epoch):
        self.assertTrue(self.controller.observe_read("worker", epoch, job)["allowed"])
        result = self.controller.capture_artifact("worker", epoch, job, b"report", artifact)
        self.assertTrue(result["allowed"])

    def history(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT sequence,kind FROM authority_events ORDER BY sequence").fetchall()
            tail, = db.execute("SELECT last_sequence FROM history_metadata").fetchone()
        self.assertEqual([seq for seq, _ in rows], list(range(1, tail + 1)))
        return [kind for _, kind in rows]

    def snapshot(self):
        with closing(sqlite3.connect(self.path)) as db:
            return list(db.iterdump())

    def test_history_insert_failure_rolls_back_every_mutation(self):
        c = self.controller
        c.register_job("B", "tenant", "sink")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER stop_history AFTER INSERT ON authority_events
                          BEGIN SELECT RAISE(ABORT, 'test history write failed'); END""")
        before = self.snapshot()
        for kind, operation in (
            ("register", lambda: c.register_job("C", "tenant", "sink")),
            ("start", lambda: c.start_worker("worker")),
            ("read", lambda: c.observe_read("worker", self.epoch, "B")),
            ("capture", lambda: c.capture_artifact("worker", self.epoch, "A1", b"x", "other")),
            ("commit", lambda: c.commit_artifact("original", "sink", "output")),
            ("retire", lambda: c.retire_worker("worker", self.epoch)),
            ("fault", lambda: c.mark_unknown("worker", self.epoch)),
            ("revoke", lambda: c.revoke_job("A1")),
        ):
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(sqlite3.IntegrityError, "test history write failed"):
                    operation()
                self.assertEqual(self.snapshot(), before)

    def test_repeated_reads_are_observations_but_retries_are_not_changes(self):
        c = self.controller
        self.capture("A1", "original", self.epoch)
        for _ in range(2):
            self.assertTrue(c.revoke_job("A1")["allowed"])
            self.assertTrue(c.mark_unknown("worker", self.epoch)["allowed"])
        self.assertFalse(c.observe_read("worker", self.epoch, "A1")["allowed"])
        self.assertFalse(c.commit_artifact("original", "sink", "output")["allowed"])
        self.assertEqual(self.history(), ["register", "start", "read", "capture",
                                          "read", "revoke", "fault"])

    def test_process_exit_after_history_write_recovers_without_partial_commit(self):
        before = self.snapshot()
        program = """
import os, sys
from cohortguard.temporal import TemporalController

class Interrupted(TemporalController):
    def _record(self, connection, kind, **data):
        result = super()._record(connection, kind, **data)
        if kind == 'commit' and connection.in_transaction:
            os._exit(73)
        return result

Interrupted(sys.argv[1]).commit_artifact('original', 'sink', 'output')
"""
        child = subprocess.run([sys.executable, "-B", "-c", program, str(self.path)],
                               cwd=Path(__file__).resolve().parents[1], timeout=20,
                               capture_output=True, text=True)
        self.assertEqual(child.returncode, 73, child.stderr)
        reopened = TemporalController(self.path)
        self.assertEqual(self.snapshot(), before)
        result = reopened.commit_artifact("original", "sink", "output")
        self.assertEqual(result["reason"], "committed")
        self.assertEqual(result["sequence"], len(self.history()))

    def test_racing_controllers_agree_with_persisted_order(self):
        # Both clocks are identical. Only the database can order these writers.
        second = TemporalController(self.path, clock=lambda: 10)
        barrier = threading.Barrier(2, timeout=10)

        def release_pending():
            barrier.wait()
            return self.controller.commit_artifact("original", "sink", "output")

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(release_pending)
            barrier.wait()
            self.assertTrue(second.revoke_job("A1")["allowed"])
            decision = future.result(timeout=25)
        kinds = self.history()
        self.assertEqual(kinds.count("revoke"), 1)
        self.assertEqual(kinds.count("commit"), int(decision["allowed"]))
        if decision["allowed"]:
            self.assertEqual(kinds[-2:], ["commit", "revoke"])
            self.assertEqual(decision["sequence"], kinds.index("commit") + 1)
        else:
            self.assertEqual(decision["reason"], "source_revoked")
        with closing(sqlite3.connect(self.path)) as db:
            expected = int(decision["allowed"])
            self.assertEqual(db.execute("SELECT count(*) FROM effects").fetchone(), (expected,))
            self.assertEqual(db.execute("SELECT bytes_used,releases_used FROM jobs").fetchone(),
                             (6 * expected, expected))

    def test_exact_retry_keeps_original_sequence_after_revocation_and_late_fault(self):
        c = self.controller
        released = c.commit_artifact("original", "sink", "output")
        self.assertEqual(released["sequence"], len(self.history()))
        c.retire_worker("worker", self.epoch)
        c.revoke_job("A1")
        c.register_job("A2", "tenant", "sink")
        self.capture("A2", "replacement", c.start_worker("worker"))
        self.assertEqual(c.commit_artifact("original", "sink", "again")["reason"], "source_revoked")
        self.assertTrue(c.mark_unknown("worker", self.epoch)["allowed"])
        self.assertTrue(c.commit_artifact("replacement", "sink", "fresh")["allowed"])
        before = self.snapshot()
        reopened = TemporalController(self.path)
        replay = reopened.commit_artifact("original", "sink", "output")
        self.assertTrue(replay["allowed"] and replay["replayed"])
        self.assertEqual(replay["sequence"], released["sequence"])
        for artifact, destination in (("replacement", "sink"), ("original", "other")):
            result = reopened.commit_artifact(artifact, destination, "output")
            self.assertEqual(result["reason"], "idempotency_conflict")
        self.assertEqual(self.snapshot(), before)

    def test_legacy_ledgers_and_direct_release_cannot_mix_with_temporal_history(self):
        before = self.snapshot()
        for legacy in (ReleaseController, EscrowController):
            with self.subTest(controller=legacy.__name__):
                with self.assertRaises(ValueError):
                    legacy(self.path)
                old = self.path.with_name(legacy.__name__ + ".sqlite")
                legacy(old).register_job("A", "tenant", "sink")
                original = old.read_bytes()
                with self.assertRaises(ValueError):
                    TemporalController(old)
                self.assertEqual(old.read_bytes(), original)
        with self.assertRaises(ValueError):
            self.controller.release("worker", self.epoch, "A1", "sink", b"direct", "bypass")
        self.assertEqual(self.snapshot(), before)

    def test_legacy_writer_rejects_a_conflicting_history_marker(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE controller_metadata SET schema_version=1")
            db.commit()
        for controller in (ReleaseController, EscrowController, TemporalController):
            with self.subTest(controller=controller.__name__), self.assertRaises(ValueError):
                controller(self.path)

    def test_partial_or_unsupported_history_is_never_reinitialized(self):
        for statement in (
            "DROP TABLE authority_events",
            "DROP TABLE history_metadata",
            "DROP INDEX original_commit",
            "UPDATE history_metadata SET schema_version=99",
            """DROP TABLE escrow_effects;
               DROP TABLE escrow_sources;
               DROP TABLE escrow_artifacts;
               DROP TABLE escrow_epoch_faults;
               DROP TABLE escrow_metadata;""",
        ):
            with self.subTest(statement=statement):
                path = self.path.with_name("partial.sqlite")
                with closing(sqlite3.connect(self.path)) as db, closing(sqlite3.connect(path)) as copy:
                    db.backup(copy)
                    copy.executescript(statement)
                before = path.read_bytes()
                with self.assertRaises(ValueError):
                    TemporalController(path)
                self.assertEqual(path.read_bytes(), before)
