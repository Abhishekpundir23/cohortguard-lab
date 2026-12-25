"""Inspect actual effects while permissions and worker lifetimes change."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from cohortguard.core import ReleaseController
from cohortguard.escrow import EscrowController


class EscrowCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "reports.sqlite"
        self.now = 100.0
        self.controller = EscrowController(self.db, clock=lambda: self.now)

    def rows(self, table):
        with sqlite3.connect(self.db) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute(f"SELECT * FROM {table}")]

    def job(self, job="a", destination="sink", **kwargs):
        self.controller.register_job(job, f"tenant-{job}", destination, **kwargs)

    def worker(self, jobs=("a",), worker="w"):
        epoch = self.controller.start_worker(worker)
        for job in jobs:
            self.assertTrue(self.controller.observe_read(worker, epoch, job)["allowed"])
        return epoch

    def capture(self, epoch, artifact="a1", job="a", payload=b"report", worker="w"):
        return self.controller.capture_artifact(worker, epoch, job, payload, artifact)

    def commit(self, artifact="a1", effect="e", destination="sink"):
        return self.controller.commit_artifact(artifact, destination, effect)

    def test_capture_is_private_and_has_no_effect_or_quota_charge(self):
        self.job()
        epoch = self.worker()
        self.assertEqual(self.capture(epoch)["reason"], "captured")
        captured = self.controller.inspect_artifact("a1")
        self.assertEqual(captured["payload"], b"report")
        self.assertEqual(captured["source_job_ids"], ("a",))
        self.assertEqual(self.rows("effects"), [])
        self.assertEqual(self.rows("jobs")[0]["bytes_used"], 0)
        self.assertEqual(self.rows("jobs")[0]["releases_used"], 0)

    def test_later_exposure_does_not_retroactively_taint_frozen_bytes(self):
        self.job()
        self.job("b")
        epoch = self.worker()
        self.capture(epoch, "before")
        self.controller.observe_read("w", epoch, "b")
        self.capture(epoch, "after")
        self.controller.revoke_job("b")
        self.assertTrue(self.commit("before", "early-effect")["allowed"])
        self.assertEqual(self.commit("after", "late-effect")["reason"], "source_revoked")
        self.assertEqual([r["effect_id"] for r in self.rows("effects")], ["early-effect"])
        self.assertEqual(self.controller.inspect_artifact("before")["source_job_ids"], ("a",))
        self.assertEqual(self.controller.inspect_artifact("after")["source_job_ids"], ("a", "b"))

    def test_capture_retry_cannot_change_payload_job_worker_or_epoch(self):
        self.job()
        self.job("b")
        epoch = self.worker()
        self.capture(epoch)
        self.controller.observe_read("w", epoch, "b")
        retry = self.capture(epoch)
        self.assertTrue(retry["replayed"])
        self.assertEqual(self.controller.inspect_artifact("a1")["source_job_ids"], ("a",))
        for kwargs in ({"payload": b"altered"}, {"job": "b"}):
            self.assertEqual(self.capture(epoch, **kwargs)["reason"], "artifact_conflict")
        other = self.worker(worker="other")
        self.assertEqual(self.capture(other, worker="other")["reason"], "artifact_conflict")
        replacement = self.worker()
        self.assertEqual(self.capture(replacement)["reason"], "artifact_conflict")

    def test_artifact_survives_retirement_and_new_epoch(self):
        self.job()
        epoch = self.worker()
        self.capture(epoch)
        self.controller.retire_worker("w", epoch)
        self.assertEqual(self.capture(epoch, "late")["reason"], "inactive_worker")
        self.worker()
        self.assertEqual(self.capture(epoch, "late")["reason"], "stale_epoch")
        self.assertTrue(self.commit()["allowed"])
        self.assertEqual(self.rows("effects")[0]["epoch"], epoch)

    def test_wrong_claim_cannot_narrow_origins(self):
        self.job()
        self.job("b", destination="other")
        epoch = self.worker(("a", "b"))
        self.capture(epoch, payload=b"synthetic-b-data")
        self.assertEqual(self.commit()["reason"], "source_destination_mismatch")
        self.assertEqual(self.rows("effects"), [])

    def test_unobserved_job_and_unknown_worker_cannot_capture(self):
        self.job()
        self.job("b")
        epoch = self.worker()
        self.assertEqual(self.capture(epoch, job="b")["reason"], "claimed_job_not_observed")
        self.assertEqual(self.capture(epoch, worker="missing")["reason"], "unknown_worker")
        self.assertEqual(self.rows("escrow_artifacts"), [])

    def test_unknown_fault_invalidates_prior_pending_captures_even_after_reset(self):
        self.job()
        epoch = self.worker()
        self.capture(epoch)
        self.controller.mark_unknown("w", epoch)
        self.assertEqual(self.capture(epoch, "late")["reason"], "unknown_exposure")
        self.assertEqual(self.commit()["reason"], "unknown_exposure")
        replacement = self.worker()
        self.assertEqual(self.commit()["reason"], "unknown_exposure")
        self.capture(replacement, "clean")
        self.assertTrue(self.commit("clean")["allowed"])

    def test_delayed_fault_can_invalidate_an_already_retired_epoch(self):
        self.job()
        epoch = self.worker()
        self.capture(epoch)
        self.controller.retire_worker("w", epoch)
        replacement = self.worker()
        self.capture(replacement, "clean")
        self.assertTrue(self.controller.mark_unknown("w", epoch)["allowed"])
        self.assertEqual(self.commit()["reason"], "unknown_exposure")
        self.assertTrue(self.commit("clean")["allowed"])
        self.assertFalse(self.controller.mark_unknown("missing", 1)["allowed"])
        self.assertFalse(self.controller.mark_unknown("w", 999)["allowed"])

    def test_current_core_unknown_flag_is_also_checked(self):
        self.job()
        epoch = self.worker()
        self.capture(epoch)
        # Defensive compatibility check only. Mixing monitors is unsupported;
        # subsequent epoch replacement must use the escrow monitor throughout.
        ReleaseController(self.db).mark_unknown("w", epoch)
        self.assertEqual(self.commit()["reason"], "unknown_exposure")

    def test_selective_clean_regeneration_preserves_other_artifacts(self):
        for job in ("a", "b", "c"):
            self.job(job)
        epoch = self.worker()
        self.capture(epoch, "a-before")
        self.controller.observe_read("w", epoch, "b")
        self.capture(epoch, "b-fragment", job="b")
        self.controller.observe_read("w", epoch, "c")
        self.capture(epoch, "c-contaminated", job="c")
        self.controller.revoke_job("b")
        self.assertTrue(self.commit("a-before", "a-effect")["allowed"])
        self.assertFalse(self.commit("b-fragment", "b-effect")["allowed"])
        self.assertFalse(self.commit("c-contaminated", "c-effect")["allowed"])
        self.controller.retire_worker("w", epoch)
        clean = self.worker(("c",), "clean")
        self.capture(clean, "c-clean", "c", worker="clean")
        self.assertTrue(self.commit("c-clean", "c-effect")["allowed"])
        self.assertEqual({r["job_id"] for r in self.rows("effects")}, {"a", "c"})

    def test_eligibility_is_advisory_and_revocation_before_commit_wins(self):
        self.job()
        epoch = self.worker()
        self.capture(epoch)
        self.assertTrue(self.controller.artifact_eligibility("a1", "sink")["allowed"])
        self.controller.revoke_job("a")
        self.assertEqual(self.commit()["reason"], "source_revoked")
        self.assertEqual(self.rows("effects"), [])

    def test_capture_after_revocation_is_private_and_never_permission(self):
        self.job()
        epoch = self.worker()
        self.controller.revoke_job("a")
        self.assertTrue(self.capture(epoch)["allowed"])
        self.assertFalse(self.commit()["allowed"])
        self.assertEqual(self.rows("effects"), [])

    def test_expiry_and_wrong_destination_checked_at_commit(self):
        self.job(expires_at=101)
        epoch = self.worker()
        self.capture(epoch)
        self.assertEqual(self.commit(destination="wrong")["reason"], "source_destination_mismatch")
        self.now = 101
        self.assertEqual(self.commit()["reason"], "source_expired")
        self.assertEqual(self.rows("effects"), [])

    def test_budget_charges_all_captured_sources_and_claimed_effect_only(self):
        self.job(byte_budget=6, max_releases=1)
        self.job("b", byte_budget=6)
        epoch = self.worker(("a", "b"))
        self.capture(epoch)
        self.assertTrue(self.commit()["allowed"])
        jobs = {row["job_id"]: row for row in self.rows("jobs")}
        self.assertEqual((jobs["a"]["bytes_used"], jobs["b"]["bytes_used"]), (6, 6))
        self.assertEqual((jobs["a"]["releases_used"], jobs["b"]["releases_used"]), (1, 0))
        self.assertEqual(self.commit(effect="e2")["reason"], "release_limit")

    def test_escrow_and_immediate_releases_share_quotas(self):
        self.job(byte_budget=6)
        epoch = self.worker()
        self.capture(epoch)
        self.assertTrue(self.controller.release("w", epoch, "a", "sink", b"direct", "direct")["allowed"])
        self.assertEqual(self.commit()["reason"], "byte_budget")
        self.assertEqual(self.commit(effect="direct")["reason"], "idempotency_conflict")
        self.assertEqual(len(self.rows("effects")), 1)

    def test_exact_effect_retry_reports_history_after_revoke_without_recharge(self):
        self.job()
        epoch = self.worker()
        self.capture(epoch)
        self.capture(epoch, "same-bytes-different-id")
        self.assertTrue(self.commit()["allowed"])
        self.controller.revoke_job("a")
        self.controller.retire_worker("w", epoch)
        retry = self.commit()
        self.assertTrue(retry["allowed"])
        self.assertTrue(retry["replayed"])
        self.assertEqual(self.commit("same-bytes-different-id")["reason"], "idempotency_conflict")
        self.assertEqual(self.commit(destination="other")["reason"], "idempotency_conflict")
        self.assertEqual(len(self.rows("effects")), 1)
        self.assertEqual(self.rows("jobs")[0]["bytes_used"], 6)

    def test_concurrent_different_effects_cannot_overdraw_quota(self):
        self.job(byte_budget=6)
        epoch = self.worker()
        self.capture(epoch)
        barrier = threading.Barrier(8)

        def commit(index):
            controller = EscrowController(self.db, clock=lambda: self.now)
            barrier.wait()
            return controller.commit_artifact("a1", "sink", f"e{index}")

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(commit, range(8)))
        self.assertEqual(sum(result["allowed"] for result in results), 1)
        self.assertEqual(len(self.rows("effects")), 1)
        self.assertEqual(self.rows("jobs")[0]["bytes_used"], 6)

    def test_concurrent_exact_retries_commit_once(self):
        self.job(byte_budget=6)
        epoch = self.worker()
        self.capture(epoch)
        barrier = threading.Barrier(8)

        def commit(_):
            controller = EscrowController(self.db, clock=lambda: self.now)
            barrier.wait()
            return controller.commit_artifact("a1", "sink", "e")

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(commit, range(8)))
        self.assertTrue(all(result["allowed"] for result in results))
        self.assertEqual(sum(not result["replayed"] for result in results), 1)
        self.assertEqual(len(self.rows("escrow_effects")), 1)
        self.assertEqual(self.rows("jobs")[0]["releases_used"], 1)

    def test_reopened_controller_preserves_artifact_and_fault_history(self):
        self.job()
        epoch = self.worker()
        self.capture(epoch)
        self.controller = EscrowController(self.db, clock=lambda: self.now)
        self.assertEqual(self.controller.inspect_artifact("a1")["payload"], b"report")
        self.assertTrue(self.commit()["allowed"])
        self.controller.mark_unknown("w", epoch)
        self.controller = EscrowController(self.db, clock=lambda: self.now)
        self.assertEqual(self.commit(effect="new")["reason"], "unknown_exposure")

    def test_transaction_failure_rolls_back_effect_and_quota(self):
        self.job()
        epoch = self.worker()
        self.capture(epoch)
        with sqlite3.connect(self.db) as connection:
            connection.execute("CREATE TRIGGER reject_escrow_binding BEFORE INSERT ON escrow_effects "
                               "BEGIN SELECT RAISE(ABORT, 'test failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.commit()
        self.assertEqual(self.rows("effects"), [])
        self.assertEqual(self.rows("jobs")[0]["bytes_used"], 0)
        self.assertEqual(self.rows("jobs")[0]["releases_used"], 0)

    def test_incomplete_provenance_fails_closed(self):
        self.job()
        self.job("b")
        epoch = self.worker(("a", "b"))
        self.capture(epoch)
        with sqlite3.connect(self.db) as connection:
            connection.execute("DELETE FROM escrow_sources WHERE source_job_id='b'")
        self.assertEqual(self.commit()["reason"], "incomplete_provenance")
        self.assertEqual(self.rows("effects"), [])

    def test_unknown_artifact_bounds_and_strict_payload_type(self):
        self.job()
        epoch = self.worker()
        self.assertIsNone(self.controller.inspect_artifact("missing"))
        self.assertEqual(self.commit("missing")["reason"], "unknown_artifact")
        self.assertFalse(self.controller.artifact_eligibility("missing", "sink")["allowed"])
        with self.assertRaises(ValueError):
            self.capture(epoch, payload=b"x" * 65537)
        with self.assertRaises(TypeError):
            self.capture(epoch, payload="text")
        self.assertTrue(self.capture(epoch, payload=b"x" * 65536)["allowed"])

    def test_only_cohort_ledgers_can_gain_explicit_versioned_escrow(self):
        for mode in ("unrestricted", "job_scope", "taint_baseline"):
            with self.assertRaisesRegex(ValueError, "cohort"):
                EscrowController(self.db, mode=mode)
            path = Path(self.temp.name) / f"{mode}.sqlite"
            ReleaseController(path, mode=mode)
            with self.assertRaisesRegex(ValueError, "policy mode"):
                EscrowController(path)
        path = Path(self.temp.name) / "core-only.sqlite"
        ReleaseController(path)
        EscrowController(path)
        with sqlite3.connect(path) as connection:
            self.assertEqual(connection.execute("SELECT schema_version FROM controller_metadata").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT schema_version FROM escrow_metadata").fetchone()[0], 1)

    def test_partial_or_unsupported_escrow_schema_fails_closed(self):
        with sqlite3.connect(self.db) as connection:
            connection.execute("UPDATE escrow_metadata SET schema_version=999")
        with self.assertRaisesRegex(ValueError, "escrow schema version"):
            EscrowController(self.db)
        with sqlite3.connect(self.db) as connection:
            connection.execute("DROP TABLE escrow_metadata")
        with self.assertRaisesRegex(ValueError, "escrow schema"):
            EscrowController(self.db)


if __name__ == "__main__":
    unittest.main()
