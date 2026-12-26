"""Exact small-queue reset planning with source-materialization costs.

This is a cost-model experiment, not an authorization mechanism or a novelty
claim. Tasks are independent reports in a fixed order, and all source grants
initially permit the same sink. One unknown source is revoked after every
initial artifact has been captured and before any artifact is released.

An epoch materializes each source at most once. Recovery can reuse the final
epoch only when it has not read the revoked source; otherwise all repairs share
one clean epoch. The planner sees calibrated costs, never the future event.
"""

from collections.abc import Mapping
from itertools import combinations
import math

from .recovery import Task


MAX_TASKS = 12


def _cost(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite nonnegative number")
    try:
        result = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} is too large") from error
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"{name} must be a finite nonnegative number")
    return result


def _prepare(tasks, scan_costs, materialize_cost, reset_cost):
    tasks = tuple(tasks)
    if not 1 <= len(tasks) <= MAX_TASKS:
        raise ValueError(f"the exact stateful planner supports 1..{MAX_TASKS} queued tasks")
    if any(not isinstance(task, Task) for task in tasks):
        raise ValueError("tasks must be recovery.Task instances")
    if len({task.task_id for task in tasks}) != len(tasks):
        raise ValueError("task identities must be unique")
    if not isinstance(scan_costs, Mapping):
        raise ValueError("scan_costs must map work units to scan costs")
    costs = {}
    for work, value in scan_costs.items():
        if type(work) is not int or work <= 0:
            raise ValueError("scan-cost keys must be positive integer work units")
        costs[work] = _cost(value, f"scan_costs[{work}]")
    if any(task.work not in costs for task in tasks):
        raise ValueError("scan_costs must include every queued task's work units")
    return tasks, costs, _cost(materialize_cost, "materialize_cost"), _cost(reset_cost, "reset_cost")


def _cuts(cuts, count):
    cuts = tuple(cuts)
    if any(type(cut) is not int or not 0 < cut < count for cut in cuts):
        raise ValueError("cuts must be integer interior task boundaries")
    if cuts != tuple(sorted(set(cuts))):
        raise ValueError("cuts must be sorted and unique")
    return cuts


def _score(tasks, cuts, scans, materialize_cost, reset_cost):
    origins = []
    cache = set()
    initial_materializations = 0
    for position, task in enumerate(tasks):
        if position in cuts:
            cache = set()
        if task.source not in cache:
            initial_materializations += 1
            cache.add(task.source)
        origins.append(frozenset(cache))

    scan_total = sum(scans[task.work] for task in tasks)
    materialization_total = initial_materializations * materialize_cost
    reset_total = len(cuts) * reset_cost
    initial = scan_total + materialization_total + reset_total
    debts = {}
    repair_materializations = {}
    repair_resets = {}
    for revoked in sorted({task.source for task in tasks}):
        repairs = [task for task, possible in zip(tasks, origins)
                   if revoked in possible and task.source != revoked]
        reset_needed = bool(repairs) and revoked in cache
        available = set() if reset_needed else cache
        missing = {task.source for task in repairs} - available
        repair_materializations[revoked] = len(missing)
        repair_resets[revoked] = int(reset_needed)
        debts[revoked] = (sum(scans[task.work] for task in repairs)
                          + len(missing) * materialize_cost
                          + int(reset_needed) * reset_cost)
    worst = max(debts.values())
    objective = initial + worst
    if not all(math.isfinite(value) for value in (initial, worst, objective)):
        raise ValueError("aggregate cost exceeds the supported finite numeric range")
    return {
        "cuts": list(cuts),
        "initial_cost": initial,
        "initial_scan_cost": scan_total,
        "initial_materialization_cost": materialization_total,
        "initial_reset_cost": reset_total,
        "initial_materializations": initial_materializations,
        "collateral_repair_by_source": debts,
        "repair_materializations_by_source": repair_materializations,
        "repair_resets_by_source": repair_resets,
        "worst_collateral_repair": worst,
        "objective": objective,
    }


def score(tasks, cuts, scan_costs, materialize_cost, reset_cost):
    """Score a partition; all costs must use the same unit (for example ms).

    Materialization cost is per distinct source per epoch. Scan cost is per
    task work value, excluding materialization. Initial scans cannot be omitted
    from reported total cost, even though they are constant across partitions.
    """
    tasks, scans, materialize_cost, reset_cost = _prepare(
        tasks, scan_costs, materialize_cost, reset_cost)
    return _score(tasks, _cuts(cuts, len(tasks)), scans, materialize_cost, reset_cost)


def plan(tasks, scan_costs, materialize_cost, reset_cost, max_resets=None):
    """Enumerate all permitted partitions of a known queue of at most 12 tasks.

    Minimize total initial cost plus worst single-source repair cost. Ties use
    lower worst repair cost, fewer cuts, then lexicographic boundary positions.
    This finite optimum says nothing about optimal real completion time.
    """
    tasks, scans, materialize_cost, reset_cost = _prepare(
        tasks, scan_costs, materialize_cost, reset_cost)
    if max_resets is None:
        max_resets = len(tasks) - 1
    if type(max_resets) is not int or not 0 <= max_resets < len(tasks):
        raise ValueError("max_resets outside queued-task range")
    best = None
    considered = 0
    for count in range(max_resets + 1):
        for cuts in combinations(range(1, len(tasks)), count):
            result = _score(tasks, cuts, scans, materialize_cost, reset_cost)
            key = (result["objective"], result["worst_collateral_repair"], count, cuts)
            considered += 1
            if best is None or key < best[0]:
                best = key, result
    return {**best[1], "partitions_considered": considered, "max_resets": max_resets}


def baseline_plans(tasks, scan_costs, materialize_cost, reset_cost):
    """All policies share the same source cache, repair rule and cost inputs."""
    tasks, scans, materialize_cost, reset_cost = _prepare(
        tasks, scan_costs, materialize_cost, reset_cost)
    choices = {
        "reset_each": tuple(range(1, len(tasks))),
        "source_boundary": tuple(i for i in range(1, len(tasks))
                                 if tasks[i].source != tasks[i - 1].source),
        "fixed_pairs": tuple(range(2, len(tasks), 2)),
        "reactive_only": (),
    }
    rows = {name: _score(tasks, cuts, scans, materialize_cost, reset_cost)
            for name, cuts in choices.items()}
    rows["minimax"] = plan(tasks, scans, materialize_cost, reset_cost)
    return rows
