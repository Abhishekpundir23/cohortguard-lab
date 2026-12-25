"""Independent small-instance oracle for the reset-placement objective.

The reference simulates one revocation at a time, rather than calling score()
or exposures(). It verifies shared recovery, reset budgets, and every tie-break
component over 2,916 combinations of queues, fees, and budgets.
"""

import itertools
import unittest

from cohortguard.recovery import Task, plan


def simulated_partition_key(tasks, cuts, reset_fee):
    """Cost of an initial run followed by one end-barrier revocation.

    A fragment needs repair if its worker had read the revoked source, but its
    own task does not require that source. Repairs share the final live worker
    if it is clean; otherwise one additional clean reset serves all repairs.
    """
    event_costs = []
    for revoked_source in {task.source for task in tasks}:
        worker_has_revoked_input = False
        pending_repairs = []
        for position, task in enumerate(tasks):
            if position in cuts:
                worker_has_revoked_input = False
            if task.source == revoked_source:
                worker_has_revoked_input = True
            elif worker_has_revoked_input:
                pending_repairs.append(task.work)

        repair_cost = sum(pending_repairs)
        if pending_repairs and worker_has_revoked_input:
            repair_cost += reset_fee
        event_costs.append(repair_cost)

    worst_event = max(event_costs)
    return (
        len(cuts) * reset_fee + worst_event,
        worst_event,
        len(cuts),
        cuts,
    )


class RecoveryOracleTests(unittest.TestCase):
    def test_three_source_queues_match_simulation_with_budgets_and_ties(self):
        checked = 0
        # All 3**5 ordered queues, including single-source and repeated-source
        # cases; the position-dependent work makes task costs heterogeneous.
        for sources in itertools.product("ABC", repeat=5):
            tasks = [Task(str(i), source, i + 1)
                     for i, source in enumerate(sources)]
            for reset_fee in (0, 0.5, 2, 100):
                candidates = []
                # Enumerate the reference through bitmasks, independently of
                # the implementation's combinations-by-cut-count enumeration.
                for mask in range(1 << (len(tasks) - 1)):
                    cuts = tuple(i + 1 for i in range(len(tasks) - 1)
                                 if mask & (1 << i))
                    candidates.append(simulated_partition_key(
                        tasks, cuts, reset_fee))

                for budget in (0, 2, 4):
                    expected = min(key for key in candidates
                                   if key[2] <= budget)
                    result = plan(tasks, reset_fee, max_resets=budget)
                    actual = (
                        result["objective"],
                        result["worst_collateral_repair"],
                        len(result["cuts"]),
                        tuple(result["cuts"]),
                    )
                    self.assertEqual(
                        actual, expected,
                        f"sources={sources}, reset_fee={reset_fee}, "
                        f"budget={budget}",
                    )
                    checked += 1

        self.assertEqual(checked, 2916)


if __name__ == "__main__":
    unittest.main()
