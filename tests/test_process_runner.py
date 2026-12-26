import sys
from pathlib import Path
import tempfile
import unittest

from cohortguard.process_runner import ProcessRunner
from cohortguard.recovery import Task, score
from cohortguard.recovery_bench import run_case


@unittest.skipUnless(sys.platform == "linux", "real fork/reset tests require Linux")
class ProcessRunnerTests(unittest.TestCase):
    def test_fork_reset_clears_retained_state_and_parent_reaps_child(self):
        with tempfile.TemporaryDirectory() as directory:
            with ProcessRunner("fork", directory) as runner:
                first = runner.task(Task("a", "A", 1))
                self.assertEqual(first["retained"], ["A"])
                runner.reset()
                second = runner.task(Task("b", "B", 1))
                self.assertEqual(second["retained"], ["B"])
                process = runner.process
            # Graceful template exit requires waitpid of its final child.
            self.assertEqual(process.returncode, 0)

    def test_exec_reset_clears_retained_state(self):
        with tempfile.TemporaryDirectory() as directory:
            with ProcessRunner("exec", directory) as runner:
                runner.task(Task("a", "A", 1))
                runner.reset()
                self.assertEqual(runner.task(Task("b", "B", 1))["retained"], ["B"])

    def test_report_payload_materializes_once_per_source_and_reset_erases_it(self):
        from cohortguard.report_fixture import compute_report, make_fixture
        with tempfile.TemporaryDirectory() as directory:
            with ProcessRunner("fork", directory, state_kib=256) as runner:
                first = runner.task(Task("a", "A", 1))
                repeat = runner.task(Task("a-again", "A", 1))
                self.assertTrue(first["source_materialized"])
                self.assertFalse(repeat["source_materialized"])
                self.assertEqual(first["payload"]["value"], compute_report(make_fixture("A", 256)))
                mixed = runner.task(Task("b", "B", 1))
                self.assertEqual(mixed["retained_payload_bytes"], 512 * 1024)
                runner.reset()
                clean = runner.task(Task("b-again", "B", 1))
                self.assertEqual(clean["retained"], ["B"])
                self.assertTrue(clean["source_materialized"])
                self.assertEqual(clean["retained_payload_bytes"], 256 * 1024)

    def test_report_workload_preserves_and_repairs_through_the_real_store(self):
        tasks = [Task(str(i), source, 1) for i, source in enumerate("ABBB")]
        selected = {**score(tasks, (3,), 1), "planning_ms": 0}
        with tempfile.TemporaryDirectory() as directory:
            result = run_case(tasks, [(4, "A", "after_capture")], selected,
                              "fork", Path(directory) / "case", state_kib=32)
        self.assertEqual((result["committed"], result["preserved"], result["repaired"]), (3, 1, 2))
        self.assertEqual(result["materializations"], 3)  # A+B, then clean B reused in repair
        self.assertEqual(result["retained_payload_peak_bytes"], 64*1024)
        self.assertEqual(result["forbidden_effects"], 0)

    def test_live_repair_batches_all_remaining_authorized_tasks(self):
        tasks = [Task(str(i), s, 1) for i, s in enumerate("ABBB")]
        selected = {**score(tasks, (), 1), "planning_ms": 0}
        with tempfile.TemporaryDirectory() as directory:
            result = run_case(tasks, [(4, "A", "after_capture")], selected,
                              "fork", Path(directory) / "case")
        self.assertEqual(result["committed"], 3)
        self.assertEqual(result["repaired"], 3)
        self.assertEqual(result["resets"], 1)
        self.assertEqual(result["forbidden_effects"], 0)

    def test_live_final_clean_epoch_accepts_repairs_without_an_extra_reset(self):
        tasks = [Task(str(i), s, 1) for i, s in enumerate("ABBB")]
        selected = {**score(tasks, (3,), 1), "planning_ms": 0}
        with tempfile.TemporaryDirectory() as directory:
            result = run_case(tasks, [(4, "A", "after_capture")], selected,
                              "fork", Path(directory) / "case")
        self.assertEqual(result["preserved"], 1)
        self.assertEqual(result["repaired"], 2)
        self.assertEqual(result["resets"], 1)


if __name__ == "__main__":
    unittest.main()
