"""Frozen threshold semantics; constructed examples are not holdout evidence."""

import unittest

from cohortguard.recovery import Task
from cohortguard.stateful_plan import MAX_TASKS, plan as exact_plan, score
from cohortguard.threshold_plan import plan


class ThresholdPlannerTests(unittest.TestCase):
    def test_known_cut_positions_and_shared_score_schema(self):
        tasks = [Task(str(i), source, work) for i, (source, work) in
                 enumerate(zip("ABCABC", (1, 8, 1, 1, 8, 1)))]
        result = plan(tasks, {1: 1, 8: 8}, 10, 4)
        self.assertEqual(result["cuts"], [1, 4])
        self.assertEqual(result["initial_materializations"], 6)
        self.assertEqual(result["initial_cost"], 88)
        self.assertEqual(result["collateral_repair_by_source"],
                         {"A": 0, "B": 27, "C": 15})
        self.assertEqual(result["objective"], 115)
        self.assertEqual(result, score(tasks, (1, 4), {1: 1, 8: 8}, 10, 4))

    def test_equality_does_not_cut_and_first_task_never_cuts(self):
        tasks = [Task("first", "A", 8), Task("equal", "B", 4),
                 Task("above", "C", 8), Task("below", "A", 1)]
        self.assertEqual(plan(tasks, {1: 1, 4: 4, 8: 8}, 0, 4)["cuts"], [2])
        self.assertEqual(plan(tasks[:1], {8: 8}, 0, 4)["cuts"], [])

    def test_zero_cost_boundary(self):
        tasks = [Task("first", "A", 1), Task("zero", "B", 1),
                 Task("positive", "C", 2)]
        self.assertEqual(plan(tasks, {1: 0, 2: .5}, 0, 0)["cuts"], [2])

    def test_repeated_source_repair_reuses_clean_final_cache(self):
        tasks = [Task("a", "A", 1), Task("b1", "B", 1),
                 Task("b2", "B", 1), Task("b3", "B", 8)]
        result = plan(tasks, {1: 2, 8: 20}, 10, 3)
        self.assertEqual(result["cuts"], [3])
        self.assertEqual(result["initial_materializations"], 3)
        self.assertEqual(result["initial_cost"], 59)
        self.assertEqual(result["collateral_repair_by_source"], {"A": 4, "B": 0})
        self.assertEqual(result["repair_materializations_by_source"], {"A": 0, "B": 0})
        self.assertEqual(result["repair_resets_by_source"], {"A": 0, "B": 0})
        self.assertEqual(result["objective"], 63)

    def test_materialization_changes_score_but_not_frozen_threshold(self):
        tasks = [Task("a", "A", 1), Task("b", "B", 8)]
        cheap = plan(tasks, {1: 1, 8: 8}, 0, 4)
        costly = plan(tasks, {1: 1, 8: 8}, 100, 4)
        self.assertEqual(cheap["cuts"], costly["cuts"])
        self.assertEqual(costly["objective"] - cheap["objective"], 200)

    def test_constructed_same_source_queue_differs_from_exact_minimax(self):
        # Synthetic unit example, not part of measured held-out evaluation.
        # Repeated A reports cannot contaminate another source's report.
        tasks = [Task(str(i), "A", 1) for i in range(3)]
        threshold = plan(tasks, {1: 10}, 5, 1)
        exact = exact_plan(tasks, {1: 10}, 5, 1)
        self.assertEqual(threshold["cuts"], [1, 2])
        self.assertEqual(exact["cuts"], [])
        self.assertEqual(threshold["objective"], 47)
        self.assertEqual(exact["objective"], 35)

    def test_generator_input_uses_same_validated_queue(self):
        tasks = [Task("a", "A", 1), Task("b", "B", 8)]
        self.assertEqual(plan(iter(tasks), {1: 1, 8: 8}, 2, 4),
                         plan(tasks, {1: 1, 8: 8}, 2, 4))

    def test_shared_cost_and_queue_validation(self):
        tasks = [Task("a", "A", 1), Task("b", "B", 1)]
        for invalid in (True, -1, float("nan"), float("inf"), "1"):
            for scans, materialize, reset in (
                ({1: invalid}, 1, 1), ({1: 1}, invalid, 1), ({1: 1}, 1, invalid)
            ):
                with self.subTest(scans=scans, materialize=materialize, reset=reset):
                    with self.assertRaises(ValueError):
                        plan(tasks, scans, materialize, reset)
        for scans in ({}, {True: 1}, {0: 1}, {"1": 1}, [1]):
            with self.subTest(scans=scans):
                with self.assertRaises(ValueError):
                    plan(tasks, scans, 1, 1)
        for invalid_tasks in ([], [object()],
                              [Task("same", "A", 1), Task("same", "B", 1)],
                              [Task(str(i), "A", 1) for i in range(MAX_TASKS + 1)]):
            with self.assertRaises(ValueError):
                plan(invalid_tasks, {1: 1}, 1, 1)


if __name__ == "__main__":
    unittest.main()
