"""Functional boundary tests: inspect the report store, not policy logs."""

from concurrent.futures import ThreadPoolExecutor
import itertools
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from cohortguard.core import ReleaseController


class ControllerCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "reports.sqlite"
        self.now = 100.0
        self.controller = ReleaseController(self.db, clock=lambda: self.now)

    def rows(self, table):
        with sqlite3.connect(self.db) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute(f"SELECT * FROM {table}")]

    def job(self, job_id="a", destination="dest-a", **kwargs):
        self.controller.register_job(job_id, f"tenant-{job_id}", destination, **kwargs)

    def worker(self, worker_id="w", jobs=("a",)):
        epoch = self.controller.start_worker(worker_id)
        for job_id in jobs:
            self.assertTrue(self.controller.observe_read(worker_id, epoch, job_id)["allowed"])
        return epoch

    def release(self, epoch, effect_id="e", payload=b"report", job_id="a", destination="dest-a", worker_id="w"):
        return self.controller.release(worker_id, epoch, job_id, destination, payload, effect_id)

    def test_single_source_commits_actual_blob_and_counters(self):
        self.job()
        epoch = self.worker()
        self.assertTrue(self.release(epoch)["allowed"])
        effect = self.rows("effects")[0]
        self.assertEqual((effect["payload"], effect["job_id"], effect["destination"]),
                         (b"report", "a", "dest-a"))
        self.assertEqual(self.rows("jobs")[0]["bytes_used"], 6)
        self.assertEqual(self.rows("jobs")[0]["releases_used"], 1)

    def test_mixed_source_spoof_denied_while_clean_job_survives(self):
        self.job()
        self.job("b", "dest-b")
        mixed_epoch = self.worker(jobs=("a", "b"))
        denied = self.release(mixed_epoch, job_id="b", destination="dest-b")
        self.assertEqual(denied["reason"], "source_destination_mismatch")
        clean_epoch = self.worker("clean", ("b",))
        self.assertTrue(self.release(clean_epoch, "clean-e", job_id="b", destination="dest-b", worker_id="clean")["allowed"])
        self.assertEqual([r["effect_id"] for r in self.rows("effects")], ["clean-e"])

    def test_negative_control_produces_the_forbidden_effect(self):
        self.db = Path(self.temp.name) / "negative-control.sqlite"
        self.controller = ReleaseController(self.db, mode="job_scope", clock=lambda: self.now)
        self.job()
        self.job("b", "dest-b")
        epoch = self.worker(jobs=("a", "b"))
        unsafe = ReleaseController(self.db, mode="job_scope", clock=lambda: self.now)
        result = unsafe.release("w", epoch, "b", "dest-b", b"synthetic-a-secret", "negative")
        self.assertTrue(result["allowed"])
        self.assertEqual(self.rows("effects")[0]["payload"], b"synthetic-a-secret")

    def test_unrestricted_requires_active_epoch_but_no_grant(self):
        self.db = Path(self.temp.name) / "unrestricted.sqlite"
        unsafe = ReleaseController(self.db, mode="unrestricted", clock=lambda: self.now)
        self.assertFalse(unsafe.release("w", 1, "absent", "local-sink", b"x", "e")["allowed"])
        epoch = unsafe.start_worker("w")
        self.assertTrue(unsafe.release("w", epoch, "absent", "local-sink", b"x", "e")["allowed"])
        self.assertEqual(len(self.rows("effects")), 1)

    def test_ledger_rejects_other_policy_modes_without_changing_state(self):
        self.job()
        epoch = self.worker()
        self.assertTrue(self.release(epoch)["allowed"])
        original_effects = self.rows("effects")
        original_jobs = self.rows("jobs")
        for mode in ("unrestricted", "job_scope", "taint_baseline"):
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "policy mode"):
                ReleaseController(self.db, mode=mode, clock=lambda: self.now)
        self.assertEqual(self.rows("effects"), original_effects)
        self.assertEqual(self.rows("jobs"), original_jobs)
        reopened = ReleaseController(self.db, mode="cohort", clock=lambda: self.now)
        self.assertTrue(reopened.release("w", epoch, "a", "dest-a", b"report", "e")["replayed"])

    def test_baseline_ledger_cannot_be_relabelled_as_cohort(self):
        path = Path(self.temp.name) / "unsafe.sqlite"
        unsafe = ReleaseController(path, mode="unrestricted", clock=lambda: self.now)
        epoch = unsafe.start_worker("unsafe")
        self.assertTrue(unsafe.release("unsafe", epoch, "absent", "sink", b"x", "unsafe-effect")["allowed"])
        with self.assertRaisesRegex(ValueError, "policy mode"):
            ReleaseController(path, mode="cohort", clock=lambda: self.now)
        self.assertEqual(ReleaseController(path, mode="unrestricted").mode, "unrestricted")

    def test_unversioned_database_rejected_even_if_tables_empty(self):
        for populated in (False, True):
            with self.subTest(populated=populated):
                path = Path(self.temp.name) / f"legacy-{populated}.sqlite"
                with sqlite3.connect(path) as connection:
                    connection.execute("CREATE TABLE jobs(job_id TEXT PRIMARY KEY)")
                    if populated:
                        connection.execute("INSERT INTO jobs VALUES ('legacy-job')")
                with self.assertRaisesRegex(ValueError, "unversioned"):
                    ReleaseController(path)
                with sqlite3.connect(path) as connection:
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], int(populated))
                    self.assertEqual(connection.execute(
                        "SELECT COUNT(*) FROM sqlite_master WHERE name='controller_metadata'"
                    ).fetchone()[0], 0)

    def test_missing_metadata_or_unsupported_version_fails_closed(self):
        with sqlite3.connect(self.db) as connection:
            connection.execute("UPDATE controller_metadata SET schema_version=999")
        with self.assertRaisesRegex(ValueError, "schema version"):
            ReleaseController(self.db)
        with sqlite3.connect(self.db) as connection:
            connection.execute("DELETE FROM controller_metadata")
        with self.assertRaisesRegex(ValueError, "metadata"):
            ReleaseController(self.db)

    def test_public_mode_cannot_be_changed_after_open(self):
        with self.assertRaises(AttributeError):
            self.controller.mode = "unrestricted"
        self.assertEqual(self.controller.mode, "cohort")

    def test_reads_accumulate_idempotently_and_cannot_be_forgotten(self):
        self.job()
        self.job("b", "dest-b")
        epoch = self.worker(jobs=("a", "b"))
        self.assertTrue(self.controller.observe_read("w", epoch, "b")["allowed"])
        self.assertEqual(len(self.rows("exposures")), 2)
        self.assertFalse(self.release(epoch)["allowed"])
        self.assertEqual(self.rows("effects"), [])

    def test_every_possible_source_is_charged_bytes(self):
        self.job(destination="shared", byte_budget=8)
        self.job("b", "shared", byte_budget=5)
        epoch = self.worker(jobs=("a", "b"))
        self.assertTrue(self.release(epoch, payload=b"12345", destination="shared")["allowed"])
        jobs = {row["job_id"]: row for row in self.rows("jobs")}
        self.assertEqual((jobs["a"]["bytes_used"], jobs["b"]["bytes_used"]), (5, 5))
        self.assertEqual((jobs["a"]["releases_used"], jobs["b"]["releases_used"]), (1, 0))
        self.assertEqual(self.release(epoch, "e2", payload=b"1", destination="shared")["reason"], "byte_budget")
        self.assertEqual(len(self.rows("effects")), 1)

    def test_unknown_is_sticky_until_new_epoch(self):
        self.job()
        epoch = self.worker()
        self.controller.mark_unknown("w", epoch)
        self.controller.observe_read("w", epoch, "a")
        self.assertEqual(self.release(epoch)["reason"], "unknown_exposure")
        fresh = self.worker()
        self.assertEqual(fresh, epoch + 1)
        self.assertTrue(self.release(fresh)["allowed"])

    def test_no_claimed_read_fails_closed(self):
        self.job()
        epoch = self.worker(jobs=())
        self.assertEqual(self.release(epoch)["reason"], "claimed_job_not_observed")
        self.assertEqual(self.rows("effects"), [])

    def test_retirement_and_restart_invalidate_old_epoch(self):
        self.job()
        old = self.worker()
        self.controller.retire_worker("w", old)
        self.assertEqual(self.release(old)["reason"], "inactive_worker")
        fresh = self.worker()
        self.assertEqual(self.release(old)["reason"], "stale_epoch")
        self.assertFalse(self.controller.observe_read("w", old, "a")["allowed"])
        self.assertFalse(self.controller.mark_unknown("w", old)["allowed"])
        self.assertTrue(self.release(fresh)["allowed"])

    def test_revocation_prevents_new_effect_and_read(self):
        self.job()
        epoch = self.worker()
        self.controller.revoke_job("a")
        self.assertEqual(self.release(epoch)["reason"], "job_revoked")
        self.assertEqual(self.controller.observe_read("w", epoch, "a")["reason"], "job_revoked")
        self.assertEqual(self.rows("effects"), [])

    def test_revoked_other_source_blocks_shared_destination(self):
        self.job(destination="shared")
        self.job("b", "shared")
        epoch = self.worker(jobs=("a", "b"))
        self.controller.revoke_job("b")
        self.assertEqual(self.release(epoch, destination="shared")["reason"], "source_revoked")
        self.assertEqual(self.rows("effects"), [])

    def test_expiry_boundary_and_expired_other_source(self):
        self.job(destination="shared", expires_at=150)
        self.job("b", "shared", expires_at=110)
        epoch = self.worker(jobs=("a", "b"))
        self.now = 110
        self.assertEqual(self.release(epoch, destination="shared")["reason"], "source_expired")
        self.assertEqual(self.controller.observe_read("w", epoch, "b")["reason"], "job_expired")
        self.now = 150
        self.assertEqual(self.release(epoch, destination="shared")["reason"], "job_expired")

    def test_exact_retry_after_revocation_is_historical_not_new(self):
        self.job(byte_budget=6, max_releases=1)
        epoch = self.worker()
        first = self.release(epoch)
        self.controller.revoke_job("a")
        second = self.release(epoch)
        self.assertTrue(first["allowed"])
        self.assertTrue(second["allowed"])
        self.assertTrue(second["replayed"])
        self.assertEqual(second["reason"], "already_committed")
        self.assertEqual(len(self.rows("effects")), 1)
        self.assertEqual(self.rows("jobs")[0]["bytes_used"], 6)
        self.assertEqual(self.rows("jobs")[0]["releases_used"], 1)

    def test_changed_retry_payload_or_binding_is_denied(self):
        self.job()
        self.job("b", "dest-a")
        epoch = self.worker(jobs=("a", "b"))
        self.assertTrue(self.release(epoch)["allowed"])
        for changes in ({"payload": b"changed"}, {"destination": "changed"}, {"job_id": "b"}):
            with self.subTest(changes=changes):
                self.assertEqual(self.release(epoch, **changes)["reason"], "idempotency_conflict")
        self.assertEqual(len(self.rows("effects")), 1)

    def test_stale_epoch_cannot_replay_an_existing_fact(self):
        self.job()
        old = self.worker()
        self.release(old)
        self.worker()
        self.assertEqual(self.release(old)["reason"], "stale_epoch")
        self.assertEqual(len(self.rows("effects")), 1)

    def test_restart_preserves_exposure_quota_revocation_and_effects(self):
        self.job(byte_budget=7, max_releases=2)
        epoch = self.worker()
        self.release(epoch)
        self.controller = ReleaseController(self.db, clock=lambda: self.now)
        self.assertTrue(self.release(epoch)["replayed"])
        self.assertEqual(self.release(epoch, "e2", b"xx")["reason"], "byte_budget")
        self.controller.revoke_job("a")
        self.controller = ReleaseController(self.db, clock=lambda: self.now)
        self.assertEqual(self.release(epoch, "e3", b"x")["reason"], "job_revoked")
        self.assertEqual(len(self.rows("effects")), 1)

    def test_atomic_quota_race_across_separate_controllers(self):
        self.job(byte_budget=6, max_releases=1)
        epoch = self.worker()
        controllers = [ReleaseController(self.db, clock=lambda: self.now) for _ in range(12)]
        barrier = threading.Barrier(len(controllers))

        def attempt(index):
            barrier.wait()
            return controllers[index].release("w", epoch, "a", "dest-a", b"report", f"e-{index}")

        with ThreadPoolExecutor(max_workers=len(controllers)) as pool:
            results = list(pool.map(attempt, range(len(controllers))))
        self.assertEqual(sum(result["allowed"] for result in results), 1)
        self.assertEqual(len(self.rows("effects")), 1)
        self.assertEqual(self.rows("jobs")[0]["releases_used"], 1)
        self.assertEqual(self.rows("jobs")[0]["bytes_used"], 6)

    def test_atomic_retry_race_inserts_one_effect(self):
        self.job(byte_budget=6, max_releases=1)
        epoch = self.worker()
        controllers = [ReleaseController(self.db, clock=lambda: self.now) for _ in range(8)]
        barrier = threading.Barrier(len(controllers))

        def attempt(index):
            barrier.wait()
            return controllers[index].release("w", epoch, "a", "dest-a", b"report", "same")

        with ThreadPoolExecutor(max_workers=len(controllers)) as pool:
            results = list(pool.map(attempt, range(len(controllers))))
        self.assertTrue(all(result["allowed"] for result in results))
        self.assertEqual(sum(not result["replayed"] for result in results), 1)
        self.assertEqual(len(self.rows("effects")), 1)

    def test_failed_effect_insert_rolls_back_all_charges(self):
        self.job()
        epoch = self.worker()
        with sqlite3.connect(self.db) as connection:
            connection.execute("""CREATE TRIGGER reject_effect BEFORE INSERT ON effects
                                  BEGIN SELECT RAISE(ABORT, 'injected storage failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.release(epoch)
        self.assertEqual(self.rows("effects"), [])
        job = self.rows("jobs")[0]
        self.assertEqual((job["bytes_used"], job["releases_used"]), (0, 0))

    def test_zero_limits_reject_new_effect(self):
        self.job(byte_budget=0, max_releases=0)
        epoch = self.worker()
        self.assertEqual(self.release(epoch, payload=b"")["reason"], "release_limit")

    def test_duplicate_registration_cannot_resurrect_grant(self):
        self.job()
        self.controller.revoke_job("a")
        with self.assertRaises(ValueError):
            self.job()
        self.assertEqual(self.rows("jobs")[0]["revoked"], 1)

    def test_finite_numeric_and_identifier_validation(self):
        for bad in (True, False, 1.1, -1, 1 << 63):
            with self.subTest(budget=bad), self.assertRaises((TypeError, ValueError)):
                self.job(byte_budget=bad)
        for bad in (True, float("nan"), float("inf"), float("-inf"), 10 ** 1000):
            with self.subTest(expiry=str(bad)), self.assertRaises((TypeError, ValueError)):
                self.job(expires_at=bad)
        for bad in ("", " ", " padded", "bad\nname", "x" * 256, None, True):
            with self.subTest(identifier=bad), self.assertRaises((TypeError, ValueError)):
                self.controller.start_worker(bad)
        self.job()
        epoch = self.worker()
        with self.assertRaises(TypeError):
            self.release(True)
        with self.assertRaises(TypeError):
            self.release(epoch, payload="text")
        self.now = float("nan")
        with self.assertRaises(ValueError):
            self.release(epoch)
        self.assertEqual(self.rows("effects"), [])


class EquivalenceCase(unittest.TestCase):
    def test_cohort_and_independent_taint_meet_have_same_outcomes(self):
        # Cross-product varies overlapping destinations, exposure, uncertain
        # provenance, revocation, and payload size. Each arm has its own DB.
        cases = itertools.product((False, True), (False, True), (False, True),
                                  (False, True), (0, 1, 4))
        for same_destination, expose_b, unknown, revoke_b, size in cases:
            case = (same_destination, expose_b, unknown, revoke_b, size)
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                outcomes = []
                effects = []
                for mode in ("cohort", "taint_baseline"):
                    db = Path(directory) / f"{mode}.sqlite"
                    controller = ReleaseController(db, mode=mode, clock=lambda: 100.0)
                    controller.register_job("a", "ta", "d", byte_budget=3)
                    controller.register_job("b", "tb", "d" if same_destination else "other", byte_budget=3)
                    epoch = controller.start_worker("w")
                    controller.observe_read("w", epoch, "a")
                    if expose_b:
                        controller.observe_read("w", epoch, "b")
                    if unknown:
                        controller.mark_unknown("w", epoch)
                    if revoke_b:
                        controller.revoke_job("b")
                    outcomes.append(controller.release("w", epoch, "a", "d", b"x" * size, "e"))
                    with sqlite3.connect(db) as connection:
                        effects.append(connection.execute(
                            "SELECT effect_id,job_id,destination,payload FROM effects"
                        ).fetchall())
                self.assertEqual(outcomes[0], outcomes[1])
                self.assertEqual(effects[0], effects[1])


if __name__ == "__main__":
    unittest.main()
