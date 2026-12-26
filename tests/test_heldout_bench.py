"""Evidence integrity and small process checks, not the held-out benchmark."""

from itertools import product
import json
from pathlib import Path
import sys
import tempfile
import unittest

from cohortguard.heldout_bench import case_schedule, execute, heldout_queues, summarize
from cohortguard.recovery import Task
from cohortguard.recovery_bench import run_case
from cohortguard.stateful_plan import score


def calibration(engine, state_kib, output):
    """Untimed test costs; never used as performance observations."""
    return {"scan_costs_ms": {"1": 1.0, "8": 8.0},
            "materialize_cost_ms": 2.0, "reset_cost_ms": 4.0}


def observation(identity, time_ms, cuts=()):
    return {**identity, "status": "completed",
            "post_start_ms_including_planning": time_ms,
            "wall_ms_including_planning_startup_and_store": time_ms + 5,
            "allowed_tasks": 6, "committed": 6, "preserved": 4, "repaired": 2,
            "canceled": 0, "forbidden_effects": 0, "resets": 1,
            "materializations": 3, "plan": {"cuts": list(cuts)}}


class HeldoutEvidenceTests(unittest.TestCase):
    def test_schedule_is_unique_complete_factorial_with_adjacent_policy_blocks(self):
        schedule = case_schedule()
        policies = {"minimax", "threshold", "reactive_only", "reset_each",
                    "source_boundary", "fixed_pairs"}
        keys = ("engine", "repeat", "queue", "event", "policy")
        expected = set(product(("exec", "fork"), range(3),
                               ("clustered", "reordered", "repeated"),
                               ("unchanged", "late_A", "late_B", "late_C",
                                "mid_A", "two_changes"), policies))
        self.assertEqual(len(schedule), 648)
        self.assertEqual(len({row["case_id"] for row in schedule}), 648)
        self.assertEqual({tuple(row[key] for key in keys) for row in schedule}, expected)
        self.assertEqual(schedule, case_schedule())
        for offset in range(0, len(schedule), 6):
            block = schedule[offset:offset + 6]
            self.assertEqual({row["policy"] for row in block}, policies)
            self.assertEqual(len({(row["engine"], row["repeat"], row["queue"],
                                   row["event"], row["block_index"]) for row in block}), 1)

    def test_independent_final_grant_count_is_2592(self):
        # Count from the fixed event definitions and actual source requirements,
        # without consulting the driver's expected_authorized_reports constant.
        revoked = {"unchanged": set(), "late_A": {"A"}, "late_B": {"B"},
                   "late_C": {"C"}, "mid_A": {"A"}, "two_changes": {"A", "B"}}
        queues = heldout_queues()
        authorized = sum(sum(task.source not in revoked[row["event"]]
                             for task in queues[row["queue"]]) for row in case_schedule())
        self.assertEqual(authorized, 2592)
        self.assertEqual(6 * 648 - authorized, 1296)

    def test_summary_preserves_exact_paired_ratios_and_missing_pairs(self):
        schedule = case_schedule()
        by_id = {row["case_id"]: row for row in schedule}
        cases = []
        for repeat, candidate_ms, baseline_ms in ((0, 20, 10), (1, 10, 20), (2, 15, 15)):
            prefix = f"exec-{repeat}-clustered-unchanged-"
            cases.append(observation(by_id[prefix + "minimax"], candidate_ms, (1,)))
            cases.append(observation(by_id[prefix + "threshold"], baseline_ms,
                                     (2,) if repeat == 1 else (1,)))
        report = summarize(cases, schedule)
        pair = next(row for row in report["paired_comparisons"]
                    if (row["engine"], row["queue"], row["event"], row["baseline"]) ==
                    ("exec", "clustered", "unchanged", "threshold"))
        self.assertEqual([row["ratio"] for row in pair["pairs"]], [2, .5, 1])
        self.assertEqual([row["same_cuts"] for row in pair["pairs"]], [True, False, True])
        self.assertEqual(pair["median_ratio"], 1)
        self.assertEqual(pair["missing_repeats"], [])
        self.assertEqual(len(report["missing_cases"]), 642)

        # Simulate a failed/missing baseline observation. Its candidate time
        # cannot become a standalone win or be assigned a favorable ratio.
        cases = [row for row in cases if row["case_id"] != "exec-1-clustered-unchanged-threshold"]
        report = summarize(cases, schedule)
        pair = next(row for row in report["paired_comparisons"]
                    if (row["engine"], row["queue"], row["event"], row["baseline"]) ==
                    ("exec", "clustered", "unchanged", "threshold"))
        self.assertEqual([row["repeat"] for row in pair["pairs"]], [0, 2])
        self.assertEqual(pair["median_ratio"], 1.5)
        self.assertEqual(pair["missing_repeats"], [1])
        self.assertEqual(len(report["missing_cases"]), 643)
        absent = next(row for row in report["paired_comparisons"]
                      if row["engine"] == "fork" and row["baseline"] == "threshold")
        self.assertEqual(absent["pairs"], [])
        self.assertEqual(absent["missing_repeats"], [0, 1, 2])
        self.assertIsNone(absent["median_ratio"])

    def test_summary_rejects_duplicate_unknown_and_mismatched_identity(self):
        schedule = case_schedule()
        valid = observation(schedule[0], 1)
        for cases, expected in (
            ([valid, valid], schedule),
            ([{**valid, "case_id": "not-scheduled"}], schedule),
            ([{**valid, "engine": "other-engine"}], schedule),
            ([valid], schedule + [schedule[0]]),
        ):
            with self.subTest(cases=cases):
                with self.assertRaises(ValueError):
                    summarize(cases, expected)

    def test_first_contract_failure_is_journaled_and_aborts_with_missing_cases(self):
        calls = []

        def fail(tasks, events, selected, engine, output, *, state_kib):
            calls.append((engine, output))
            raise AssertionError("injected contract failure")

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "failed-run"
            report = execute(output, runner=fail, calibrator=calibration)
            saved = json.loads((output / "results.json").read_text())
            partial = json.loads((output / "results.partial.json").read_text())
            journal = [json.loads(line) for line in (output / "cases.jsonl").read_text().splitlines()]
            self.assertEqual(saved, report)
            self.assertEqual(partial, report)
            self.assertEqual(len(json.loads((output / "schedule.json").read_text())), 648)
            self.assertTrue((output / "frozen-plans.json").is_file())
        self.assertEqual(len(calls), 1)
        self.assertFalse(report["complete"])
        self.assertEqual(report["cases"], [])
        self.assertEqual(len(report["failures"]), 1)
        self.assertIn("AssertionError", report["failures"][0]["error"])
        self.assertEqual(len(report["summary"]["missing_cases"]), 648)
        self.assertEqual([row["status"] for row in journal], ["started", "failed"])
        self.assertEqual(journal[0]["case_id"], journal[1]["case_id"])
        self.assertIn("aborted", report)

    def test_calibration_failure_leaves_no_completed_cases(self):
        def unavailable(engine, state_kib, output):
            raise OSError("injected calibration failure")

        def forbidden_runner(*args, **kwargs):
            self.fail("runner must not start after calibration failure")

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "failed-calibration"
            report = execute(output, runner=forbidden_runner, calibrator=unavailable)
            self.assertTrue((output / "results.json").is_file())
            self.assertFalse((output / "frozen-plans.json").exists())
        self.assertFalse(report["complete"])
        self.assertEqual(report["cases"], [])
        self.assertEqual(report["failures"][0]["stage"], "calibration_or_planning")
        self.assertEqual(len(report["summary"]["missing_cases"]), 648)
        self.assertTrue(all(row["median_ratio"] is None
                            for row in report["summary"]["paired_comparisons"]))

    def test_output_must_be_fresh_without_changing_existing_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            sentinel = output / "existing.txt"
            sentinel.write_text("preserve")
            with self.assertRaisesRegex(ValueError, "fresh"):
                execute(output, calibrator=calibration)
            self.assertEqual(sentinel.read_text(), "preserve")
            self.assertEqual(list(output.iterdir()), [sentinel])


@unittest.skipUnless(sys.platform == "linux", "real process checks require Linux")
class HeldoutProcessTests(unittest.TestCase):
    def test_small_capture_time_and_two_change_fixtures_conserve_work(self):
        # Independent 32 KiB fixtures exercise event semantics only. These are
        # neither 2048 KiB holdout observations nor timing comparisons.
        tasks = [Task(str(i), source, 1) for i, source in enumerate("ABCABC")]
        selected = {**score(tasks, (), {1: 1}, 1, 1), "planning_ms": 0}
        events = (
            ([(3, "A", "before_capture")], 4, 2, 2, 2),
            ([(2, "A", "after_capture"), (4, "B", "after_capture")], 2, 4, 2, 0),
        )
        with tempfile.TemporaryDirectory() as directory:
            for index, (changes, allowed, canceled, preserved, repaired) in enumerate(events):
                with self.subTest(changes=changes):
                    result = run_case(tasks, changes, selected, "fork",
                                      Path(directory) / str(index), state_kib=32)
                    self.assertEqual(result["committed"], allowed)
                    self.assertEqual(result["allowed_tasks"], allowed)
                    self.assertEqual(result["canceled"], canceled)
                    self.assertEqual(result["preserved"], preserved)
                    self.assertEqual(result["repaired"], repaired)
                    self.assertEqual(result["committed"] + result["canceled"], len(tasks))
                    self.assertEqual(result["preserved"] + result["repaired"], result["committed"])
                    self.assertEqual(result["forbidden_effects"], 0)


if __name__ == "__main__":
    unittest.main()
