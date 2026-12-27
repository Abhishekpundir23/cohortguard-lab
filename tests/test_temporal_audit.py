"""Historical decisions checked against actual local effects and grant balances."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cohortguard.temporal import TemporalController
from cohortguard.temporal_audit import AuditError, audit


class TemporalAuditTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "reports.sqlite"
        self.controller = TemporalController(self.path, clock=lambda: 7)

    def variant(self, *changes):
        """Modify only a separate test snapshot, preserving the original evidence."""
        path = self.path.with_name("fixture.sqlite")
        with closing(sqlite3.connect(self.path)) as source, closing(sqlite3.connect(path)) as copy:
            source.backup(copy)
            for statement, params in changes:
                copy.execute(statement, params)
            copy.commit()
        return path

    def release_one(self):
        c = self.controller
        c.register_job("a", "tenant", "out", byte_budget=6, max_releases=1, expires_at=8)
        epoch = c.start_worker("w")
        c.observe_read("w", epoch, "a")
        c.capture_artifact("w", epoch, "a", b"report", "saved")
        return c.commit_artifact("saved", "out", "sent")

    def test_empty_snapshot_and_missing_file(self):
        self.assertEqual(audit(self.path), {"events": 0, "effects": [], "status": "ok"})
        absent = self.path.with_name("missing.sqlite")
        with self.assertRaises(AuditError):
            audit(absent)
        self.assertFalse(absent.exists())

    def test_same_final_state_depends_on_commit_order(self):
        committed = self.release_one()
        self.controller.revoke_job("a")
        retry = self.controller.commit_artifact("saved", "out", "sent")
        self.assertEqual(retry["sequence"], committed["sequence"])
        before = self.path.read_bytes()
        result = audit(self.path)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(result, {
            "status": "ok", "events": 6, "effects": [
                {"effect_id": "sent", "artifact_id": "saved", "sequence": 5,
                 "status": "authorized", "fault_sequence": None}]})

        # Reverse only the last two historical decisions. The same final effects,
        # jobs, payloads, counters and clock samples are now inconsistent.
        with closing(sqlite3.connect(self.path)) as db:
            release, revoke = db.execute(
                "SELECT kind,data FROM authority_events WHERE sequence >= 5 ORDER BY sequence"
            ).fetchall()
        path = self.variant(("UPDATE authority_events SET kind=?,data=? WHERE sequence=5", revoke),
                            ("UPDATE authority_events SET kind=?,data=? WHERE sequence=6", release))
        with self.assertRaisesRegex(AuditError, "revoked grant"):
            audit(path)

    def test_late_fault_disputes_only_the_old_epoch(self):
        self.release_one()
        c = self.controller
        c.retire_worker("w", 1)
        c.register_job("b", "tenant", "out")
        epoch = c.start_worker("w")
        c.observe_read("w", epoch, "b")
        c.capture_artifact("w", epoch, "b", b"next", "second")
        c.mark_unknown("w", 1)
        c.commit_artifact("second", "out", "fresh")
        c.commit_artifact("saved", "out", "sent")  # Historical retry after fault.
        result = audit(self.path)
        self.assertEqual(result["status"], "disputed")
        self.assertEqual([(row["effect_id"], row["status"], row["fault_sequence"])
                          for row in result["effects"]],
                         [("sent", "disputed", 11), ("fresh", "authorized", None)])

    def test_capture_freezes_origins_and_can_remain_private_after_revocation(self):
        c = self.controller
        for name in ("a", "b"):
            c.register_job(name, "tenant", "out")
        epoch = c.start_worker("w")
        for _ in range(2):
            c.observe_read("w", epoch, "a")
        c.capture_artifact("w", epoch, "a", b"one", "first")
        c.observe_read("w", epoch, "b")
        c.revoke_job("b")
        c.capture_artifact("w", epoch, "a", b"two", "second")
        c.start_worker("w")
        self.assertFalse(c.commit_artifact("second", "out", "blocked")["allowed"])
        self.assertTrue(c.commit_artifact("first", "out", "ok")["allowed"])
        result = audit(self.path)
        self.assertEqual(result["events"], 11)
        self.assertEqual([row["effect_id"] for row in result["effects"]], ["ok"])

    def test_inconsistent_materialized_records_are_rejected(self):
        self.release_one()
        for statement in (
            "UPDATE jobs SET bytes_used=0", "UPDATE jobs SET releases_used=0",
            "UPDATE workers SET active=0", "DELETE FROM exposures",
            "UPDATE escrow_artifacts SET source_count=2", "DELETE FROM escrow_sources",
            "UPDATE escrow_artifacts SET payload=x'00'", "DELETE FROM escrow_effects",
            "UPDATE effects SET destination='other'", "UPDATE effects SET payload=x'00'",
            "INSERT INTO escrow_epoch_faults VALUES ('w',1)",
            "DELETE FROM authority_events WHERE sequence=3",
            "DELETE FROM authority_events WHERE sequence=5",
            "UPDATE controller_metadata SET schema_version=1",
            "UPDATE escrow_metadata SET schema_version=2",
            "UPDATE history_metadata SET schema_version=2",
            "ALTER TABLE authority_events ADD COLUMN extra INTEGER",
            "UPDATE authority_events SET kind='unsupported' WHERE sequence=1",
            "DROP INDEX original_commit",
            "DROP TABLE history_metadata", "DROP TABLE authority_events",
        ):
            with self.subTest(statement=statement):
                path = self.variant((statement, ()))
                with self.assertRaises(AuditError):
                    audit(path)

    def test_index_name_alone_does_not_establish_commit_uniqueness(self):
        self.release_one()
        path = self.variant(("DROP INDEX original_commit", ()),
                            ("CREATE UNIQUE INDEX original_commit ON authority_events(sequence)", ()))
        with self.assertRaisesRegex(AuditError, "commit index"):
            audit(path)

    def test_every_origin_is_charged_but_only_claimed_job_spends_a_release(self):
        c = self.controller
        c.register_job("primary", "tenant", "out", max_releases=1)
        c.register_job("secondary", "tenant", "out", byte_budget=3, max_releases=0)
        epoch = c.start_worker("w")
        for job in ("primary", "secondary"):
            c.observe_read("w", epoch, job)
        c.capture_artifact("w", epoch, "primary", b"abc", "combined")
        self.assertTrue(c.commit_artifact("combined", "out", "sent")["allowed"])
        self.assertEqual(audit(self.path)["status"], "ok")
        for counter in ("bytes_used=0", "releases_used=1"):
            with self.subTest(counter=counter):
                path = self.variant((f"UPDATE jobs SET {counter} WHERE job_id='secondary'", ()))
                with self.assertRaisesRegex(AuditError, "history mismatch in jobs"):
                    audit(path)

    def test_changed_decision_inputs_fail_before_final_state_comparison(self):
        self.release_one()
        with closing(sqlite3.connect(self.path)) as db:
            data = {seq: json.loads(raw) for seq, raw in
                    db.execute("SELECT sequence,data FROM authority_events")}
        for seq, change, reason in (
            (1, {"byte_budget": 5}, "byte budget"),
            (1, {"max_releases": 0}, "release limit"),
            (3, {"checked_at": 8}, "expired grant"),
            (5, {"checked_at": 8}, "expired grant"),
            (5, {"destination": "other"}, "wrong destination"),
        ):
            with self.subTest(seq=seq, change=change):
                path = self.variant(("UPDATE authority_events SET data=? WHERE sequence=?",
                                     (json.dumps({**data[seq], **change}), seq)))
                with self.assertRaisesRegex(AuditError, reason):
                    audit(path)

    def test_malformed_events_never_get_a_clean_certificate(self):
        self.release_one()
        for value in ('[]', '{}', '{"worker_id":"w","epoch":true}',
                      '{"worker_id":"w","epoch":1,"epoch":1}',
                      '{"worker_id":"w","epoch":1,"extra":"unused"}'):
            with self.subTest(value=value):
                path = self.variant(("UPDATE authority_events SET data=? WHERE sequence=2", (value,)))
                with self.assertRaises(AuditError):
                    audit(path)


if __name__ == "__main__":
    unittest.main()
