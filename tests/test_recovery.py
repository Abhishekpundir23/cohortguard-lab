import itertools
import unittest

from cohortguard.recovery import Task, baseline_plans, exposures, plan, score


class RecoveryPlannerTests(unittest.TestCase):
    def test_capture_time_exposure_is_a_prefix(self):
        tasks = [Task(str(i), s, 1) for i, s in enumerate("ABAC")]
        self.assertEqual(exposures(tasks, (2,)), (
            frozenset("A"), frozenset("AB"), frozenset("A"), frozenset("AC")))

    def test_same_source_has_no_collateral_debt(self):
        tasks = [Task(str(i), "A", 9) for i in range(4)]
        result = plan(tasks, 3)
        self.assertEqual(result["cuts"], [])
        self.assertEqual(result["objective"], 0)

    def test_source_costs_accumulate_across_segments(self):
        tasks = [Task(str(i), s, 1) for i, s in enumerate("ABAC")]
        self.assertEqual(score(tasks, (2,), 0)["collateral_repair_by_source"]["A"], 2)

    def test_excludes_actual_revoked_work_not_all_blocked_work(self):
        tasks = [Task("a", "A", 100), Task("b", "B", 7)]
        self.assertEqual(score(tasks, (), 2)["collateral_repair_by_source"],
                         {"A": 9, "B": 0})

    def test_zero_cost_reset_wins_and_no_reset_budget_is_respected(self):
        tasks = [Task(str(i), s, 1) for i, s in enumerate("ABCA")]
        self.assertEqual(plan(tasks, 0)["objective"], 0)
        self.assertEqual(plan(tasks, 0, max_resets=0)["cuts"], [])

    def test_matches_independent_bruteforce_small_queues(self):
        # Independent per-revocation simulation rather than repeating score().
        for sources in itertools.product("AB", repeat=4):
            tasks = [Task(str(i), s, i + 1) for i, s in enumerate(sources)]
            objectives = []
            for flags in itertools.product((False, True), repeat=3):
                losses = []
                for revoked in set(sources):
                    contaminated = False
                    repair = 0
                    for i, t in enumerate(tasks):
                        if i and flags[i - 1]:
                            contaminated = False
                        contaminated |= t.source == revoked
                        if contaminated and t.source != revoked:
                            repair += t.work
                    if repair and contaminated:
                        repair += 2
                    losses.append(repair)
                objectives.append(sum(flags) * 2 + max(losses))
            self.assertEqual(plan(tasks, 2)["objective"], min(objectives))

    def test_repairs_share_clean_epoch(self):
        tasks = [Task(str(i), s, 1) for i, s in enumerate("ABBB")]
        self.assertEqual(score(tasks, (), 5)["collateral_repair_by_source"]["A"], 8)
        # Last clean B-only epoch can accept earlier authorized B repairs.
        self.assertEqual(score(tasks, (3,), 5)["collateral_repair_by_source"]["A"], 2)

    def test_candidate_dominates_fixed_plans_only_in_stated_model(self):
        tasks = [Task(str(i), s, 5 + i) for i, s in enumerate("ABCCAB")]
        rows = baseline_plans(tasks, 3)
        self.assertLessEqual(rows["minimax"]["objective"],
                             min(row["objective"] for row in rows.values()))

    def test_bounded_and_unambiguous_inputs(self):
        for bad in (True, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                plan([Task("a", "A", 1)], bad)
        with self.assertRaises(ValueError):
            plan([Task(str(i), "A", 1) for i in range(17)], 1)
        with self.assertRaises(ValueError):
            exposures([Task("a", "A", 1), Task("b", "B", 1)], (True,))


if __name__ == "__main__":
    unittest.main()
