"""Frozen simple baseline for the source-dependent report comparison.

Reset before a task after the first only when its calibrated warm task cost
exceeds the reset cost. Equality means no cut. This rule was identified after
the initial screening; it is not a new optimizer or an authorization policy.
It ignores source relationships when choosing cuts, while its reported score
uses the same cache and repair assumptions as the exact stateful planner.
"""

from .stateful_plan import score


def plan(tasks, scan_costs, materialize_cost, reset_cost):
    """Return the shared score schema for the fixed threshold partition.

    Costs must use the same unit. ``scan_costs`` contains the calibrated warm task
    cost by work value (including IPC in the current benchmark). Materialization
    cost affects the reported objective, never the frozen threshold decision.
    The shared scorer validates inputs and bounds the queue to the same 12 tasks
    as the candidate; this baseline does not receive permission-event information.
    """
    tasks = tuple(tasks)
    uncut = score(tasks, (), scan_costs, materialize_cost, reset_cost)
    cuts = tuple(index for index, task in enumerate(tasks)
                 if index > 0 and float(scan_costs[task.work]) > float(reset_cost))
    if not cuts:
        return uncut
    return score(tasks, cuts, scan_costs, materialize_cost, reset_cost)
