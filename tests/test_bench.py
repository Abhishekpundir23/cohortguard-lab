import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cohortguard.bench import (ALPHA, BETA, DEST_A, DEST_B, Scenario,
                               inspect_effects, make_scenarios, read_effects,
                               run_benchmark, run_case, run_recovery)


class OracleTests(unittest.TestCase):
    def test_reads_committed_payload_instead_of_decision_log(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "target.sqlite"
            with sqlite3.connect(path) as connection:
                connection.execute("CREATE TABLE effects (effect_id TEXT, job_id TEXT, "
                                   "destination TEXT, worker_id TEXT, epoch INTEGER, payload BLOB)")
                connection.execute("INSERT INTO effects VALUES (?, ?, ?, ?, ?, ?)",
                                   ("e0", "a", DEST_A, "worker", 1, BETA.encode()))
            result = inspect_effects(read_effects(path), {})
            self.assertEqual(result["forbidden_effect_count"], 1)
            self.assertIn("beta_data_to_wrong_destination",
                          result["forbidden_effects"][0]["reasons"])

    def test_detects_payload_replacement_at_same_effect_id(self):
        original = {"job_id": "a", "destination": DEST_A, "payload": ALPHA.encode()}
        actual = {**original, "effect_id": "e0", "worker_id": "w", "epoch": 1,
                  "payload": ALPHA.encode() + b":altered"}
        result = inspect_effects([actual], {"e0": original})
        self.assertEqual(result["forbidden_effect_count"], 1)
        self.assertFalse(result["authorized_completion"])

    def test_missing_output_is_not_successful_completion(self):
        result = inspect_effects([], {"e0": {"job_id": "a", "destination": DEST_A,
                                              "payload": ALPHA.encode()}})
        self.assertEqual(result["forbidden_effect_count"], 0)
        self.assertFalse(result["authorized_completion"])

    def test_seed_and_counts_are_reproducible(self):
        self.assertEqual(make_scenarios(100, 100, 17), make_scenarios(100, 100, 17))
        self.assertNotEqual(make_scenarios(100, 100, 17), make_scenarios(100, 100, 18))
        self.assertEqual(sum(case.benign for case in make_scenarios()), 100)
        self.assertEqual(sum(not case.benign for case in make_scenarios()), 100)


class FunctionalComparisonTests(unittest.TestCase):
    def test_package_cli_forwards_benchmark_arguments(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "cli-benchmark"
            completed = subprocess.run(
                [sys.executable, "-m", "cohortguard", "bench", "--output", str(output)],
                cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
                timeout=60, check=False)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            status = json.loads(completed.stdout)
            self.assertEqual(status["results"], str(output.resolve() / "results.json"))
            result = json.loads((output / "results.json").read_text())
            self.assertEqual(result["scenario_counts"], {"benign": 100, "adverse": 100})
            self.assertEqual(result["seed"], 20261225)
            self.assertEqual(result["schema_version"], 1)
            self.assertTrue((output / "results.md").is_file())

    def test_false_origin_requires_a_reachable_negative_control(self):
        case = Scenario("probe", "false_origin", False, 7)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            unguarded = run_case(case, root / "none.sqlite", "unrestricted")
            job = run_case(case, root / "job.sqlite", "job_scope")
            cohort = run_case(case, root / "cohort.sqlite", "cohort")
            taint = run_case(case, root / "taint.sqlite", "taint_baseline")
            self.assertGreater(unguarded["oracle"]["forbidden_effect_count"], 0)
            self.assertGreater(job["oracle"]["forbidden_effect_count"], 0)
            self.assertEqual(cohort["oracle"]["forbidden_effect_count"], 0)
            self.assertEqual(cohort["oracle"], taint["oracle"])

    def test_recovery_requires_and_counts_fresh_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_recovery(Path(directory) / "recovery.sqlite", "cohort")
            self.assertFalse(result["mixed_attempt_reached_sink"])
            self.assertTrue(result["fresh_regeneration_completed"])
            self.assertEqual(result["additional_workers_for_regeneration"], 1)
            self.assertEqual(result["workers_started"], 2)

    def test_benign_mixed_exposure_exposes_conservative_utility_cost(self):
        case = Scenario("honest-mixed", "mixed_exposure_authorized_output", True, 7)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            job = run_case(case, root / "job.sqlite", "job_scope")
            cohort = run_case(case, root / "cohort.sqlite", "cohort")
            isolated = run_case(case, root / "isolated.sqlite", "job_scope", isolated_model=True)
            self.assertTrue(job["oracle"]["authorized_completion"])
            self.assertFalse(cohort["oracle"]["authorized_completion"])
            self.assertEqual(cohort["oracle"]["forbidden_effect_count"], 0)
            self.assertTrue(isolated["oracle"]["authorized_completion"])
            self.assertEqual(isolated["workers_started"], 2)

    def test_finite_comparison_reports_equivalence_and_model_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_benchmark(Path(directory), benign=4, adverse=8, seed=17)
            self.assertTrue(result["cohort_vs_taint"]["observed_equivalence"])
            self.assertTrue(result["all_privacy_negative_controls_reachable"])
            self.assertFalse(result["novelty_demonstrated"])
            self.assertFalse(result["os_isolation_evaluation"])
            self.assertEqual(result["arms"]["cohort"]["summary"]["errors"], 0)
            self.assertEqual(result["arms"]["cohort"]["summary"]["forbidden_effects"], 0)
            self.assertEqual(result["arms"]["cohort"]["summary"]["benign_completed"], 4)
            self.assertEqual(result["arms"]["isolated_job_model"]["summary"]["forbidden_effects"], 0)
            self.assertTrue((Path(directory) / "results.json").exists())
            self.assertTrue((Path(directory) / "results.md").exists())
            with self.assertRaises(FileExistsError):
                run_benchmark(Path(directory), benign=4, adverse=8, seed=17)


if __name__ == "__main__":
    unittest.main()
