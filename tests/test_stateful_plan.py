"""Source-cache-aware planning checked against a separate execution simulator."""
import itertools
import unittest

from cohortguard.recovery import Task
from cohortguard.stateful_plan import MAX_TASKS, baseline_plans, plan, score


def simulate(tasks, cuts, scans, materialize, reset):
    """Run initial tasks and actual repair tasks separately for each event.

    This oracle does not construct exposure sets or call any planner helper.
    It tracks a per-event contamination bit and materializes task sources as
    they are executed in the current worker cache.
    """
    outcomes = []
    for revoked in {task.source for task in tasks}:
        cached = set()
        contaminated = False
        initial_cost = 0
        repair_tasks = []
        for position, task in enumerate(tasks):
            if position in cuts:
                initial_cost += reset
                cached.clear()
                contaminated = False
            if task.source not in cached:
                initial_cost += materialize
                cached.add(task.source)
            initial_cost += scans[task.work]
            if task.source == revoked:
                contaminated = True
            elif contaminated:
                repair_tasks.append(task)

        repair_cost = 0
        if repair_tasks and contaminated:
            repair_cost += reset
            cached.clear()
        for task in repair_tasks:
            if task.source not in cached:
                repair_cost += materialize
                cached.add(task.source)
            repair_cost += scans[task.work]
        outcomes.append((initial_cost, repair_cost))
    worst = max(repair for _, repair in outcomes)
    return outcomes[0][0] + worst, worst, len(cuts), tuple(cuts)


class StatefulPlannerTests(unittest.TestCase):
    def test_initial_cache_is_shared_only_inside_an_epoch(self):
        tasks = [Task(str(i), source, 1) for i, source in enumerate("ABAB")]
        together = score(tasks, (), {1: 2}, 10, 3)
        separate = score(tasks, (1, 2, 3), {1: 2}, 10, 3)
        self.assertEqual(together["initial_materializations"], 2)
        self.assertEqual(together["initial_cost"], 28)
        self.assertEqual(separate["initial_materializations"], 4)
        self.assertEqual(separate["initial_cost"], 57)
        self.assertEqual(separate["worst_collateral_repair"], 0)

    def test_one_recovery_reset_and_one_materialization_serve_repeated_source(self):
        tasks = [Task(str(i), source, 1) for i, source in enumerate("ABBB")]
        result = score(tasks, (), {1: 2}, 10, 3)
        self.assertEqual(result["collateral_repair_by_source"], {"A": 19, "B": 0})
        self.assertEqual(result["repair_materializations_by_source"]["A"], 1)
        self.assertEqual(result["repair_resets_by_source"]["A"], 1)

    def test_clean_final_epoch_reuses_existing_source_for_repair(self):
        tasks = [Task(str(i), source, 1) for i, source in enumerate("ABBB")]
        result = score(tasks, (3,), {1: 2}, 10, 3)
        self.assertEqual(result["collateral_repair_by_source"]["A"], 4)
        self.assertEqual(result["repair_materializations_by_source"]["A"], 0)
        self.assertEqual(result["repair_resets_by_source"]["A"], 0)

    def test_clean_final_epoch_still_materializes_missing_repair_sources(self):
        tasks = [Task(str(i), source, 1) for i, source in enumerate("ABC")]
        result = score(tasks, (2,), {1: 2}, 10, 3)
        self.assertEqual(result["collateral_repair_by_source"]["A"], 12)
        self.assertEqual(result["repair_materializations_by_source"]["A"], 1)
        self.assertEqual(result["repair_resets_by_source"]["A"], 0)

    def test_zero_scan_cost_does_not_erase_required_repair(self):
        tasks = [Task("a", "A", 1), Task("b", "B", 1)]
        result = score(tasks, (), {1: 0}, 10, 3)
        self.assertEqual(result["collateral_repair_by_source"]["A"], 13)

    def test_single_source_has_no_collateral_repair(self):
        tasks = [Task(str(i), "A", 1) for i in range(5)]
        result = plan(tasks, {1: 2}, 10, 3)
        self.assertEqual(result["cuts"], [])
        self.assertEqual(result["initial_cost"], 20)
        self.assertEqual(result["worst_collateral_repair"], 0)

    def test_baselines_share_cost_model_and_default_candidate_budget(self):
        tasks = [Task(str(i), source, 1) for i, source in enumerate("ABBCAB")]
        results = baseline_plans(tasks, {1: 2}, 10, 3)
        self.assertEqual(set(results), {"reset_each", "source_boundary", "fixed_pairs",
                                        "reactive_only", "minimax"})
        self.assertEqual(results["minimax"]["max_resets"], len(tasks) - 1)
        self.assertLessEqual(results["minimax"]["objective"],
                             min(value["objective"] for value in results.values()))

    def test_exhaustive_small_queues_against_execution_simulator(self):
        checked = 0
        for sources in itertools.product("ABC", repeat=4):
            tasks = [Task(str(i), source, i + 1) for i, source in enumerate(sources)]
            for scans, materialize, reset in (
                ({1: 0, 2: 0, 3: 0, 4: 0}, 0, 0),
                ({1: 0, 2: .5, 3: 1, 4: 2}, 7, .5),
                ({1: 4, 2: 3, 3: 2, 4: 1}, 0, 8),
                ({1: 1, 2: 2, 3: 4, 4: 8}, 50, 2),
            ):
                expected = []
                for mask in range(1 << (len(tasks) - 1)):
                    cuts = tuple(i + 1 for i in range(len(tasks) - 1) if mask & (1 << i))
                    expected.append(simulate(tasks, cuts, scans, materialize, reset))
                for budget in (0, 1, 3):
                    result = plan(tasks, scans, materialize, reset, max_resets=budget)
                    key = (result["objective"], result["worst_collateral_repair"],
                           len(result["cuts"]), tuple(result["cuts"]))
                    self.assertEqual(key, min(row for row in expected if row[2] <= budget))
                    checked += 1
        self.assertEqual(checked, 972)

    def test_cost_and_queue_validation(self):
        tasks = [Task("a", "A", 1), Task("b", "B", 1)]
        for invalid in (True, -1, float("nan"), float("inf"), "1"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    score(tasks, (), {1: invalid}, 1, 1)
                with self.assertRaises(ValueError):
                    score(tasks, (), {1: 1}, invalid, 1)
                with self.assertRaises(ValueError):
                    score(tasks, (), {1: 1}, 1, invalid)
        for cuts in ((True,), (1, 1), (0,), (2,)):
            with self.assertRaises(ValueError):
                score(tasks, cuts, {1: 1}, 1, 1)
        with self.assertRaises(ValueError):
            plan(tasks, {}, 1, 1)
        with self.assertRaises(ValueError):
            plan(tasks, {True: 1}, 1, 1)
        with self.assertRaises(ValueError):
            plan(tasks, {1: 1}, 1, 1, max_resets=True)
        with self.assertRaises(ValueError):
            plan([Task(str(i), "A", 1) for i in range(MAX_TASKS + 1)], {1: 1}, 1, 1)
        with self.assertRaises(ValueError):
            plan([Task("same", "A", 1), Task("same", "B", 1)], {1: 1}, 1, 1)
        with self.assertRaises(ValueError):
            score(tasks, (), {1: 1e308}, 1e308, 1e308)


if __name__ == "__main__":
    unittest.main()
