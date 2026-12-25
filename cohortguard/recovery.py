"""Bounded reset-placement experiment; no new security primitive is claimed.

The planner sees the currently queued tasks and a measured reset-cost estimate,
not future permission events. It enumerates contiguous partitions of a fixed
order. Its objective is initial reset cost plus worst single-source collateral
repair cost. Immutable capture-time provenance is enforced separately by escrow.
"""

from dataclasses import dataclass
from itertools import combinations
import math


@dataclass(frozen=True)
class Task:
    task_id: str
    source: str
    work: int

    def __post_init__(self):
        if not isinstance(self.task_id, str) or not self.task_id:
            raise ValueError("task_id must be nonempty")
        if not isinstance(self.source, str) or not self.source:
            raise ValueError("source must be nonempty")
        if type(self.work) is not int or self.work <= 0:
            raise ValueError("work must be a positive integer")


def _validate(tasks, cuts, reset_cost):
    if not tasks or len(tasks) > 16:
        raise ValueError("the exact research planner supports 1..16 queued tasks")
    if len({t.task_id for t in tasks}) != len(tasks):
        raise ValueError("task identities must be unique")
    if isinstance(reset_cost, bool) or not isinstance(reset_cost, (int, float)):
        raise ValueError("reset cost must be numeric")
    if not math.isfinite(reset_cost) or reset_cost < 0:
        raise ValueError("reset cost must be finite and nonnegative")
    if tuple(sorted(set(cuts))) != tuple(cuts):
        raise ValueError("cuts must be sorted and unique")
    if any(type(cut) is not int or not 0 < cut < len(tasks) for cut in cuts):
        raise ValueError("cuts must be interior task boundaries")


def exposures(tasks, cuts):
    """Model the source set at each capture, not final worker memory."""
    _validate(tasks, cuts, 0)
    seen = set()
    rows = []
    for index, task in enumerate(tasks):
        if index in cuts:
            seen = set()
        seen.add(task.source)
        rows.append(frozenset(seen))
    return tuple(rows)


def score(tasks, cuts, reset_cost):
    _validate(tasks, cuts, reset_cost)
    origins = exposures(tasks, cuts)
    debt = {source: 0.0 for source in sorted({task.source for task in tasks})}
    for task, possible in zip(tasks, origins):
        for source in possible - {task.source}:
            # Source's own revoked task is not legitimate recoverable work.
            debt[source] += task.work
    # All valid tasks target the same sink. After the single event, reuse the
    # live clean epoch or reset once and replay the whole authorized repair set.
    # Per-task repair resets would artificially weaken every comparator.
    for source in debt:
        if debt[source] and source in origins[-1]:
            debt[source] += reset_cost
    worst = max(debt.values())
    return {
        "cuts": list(cuts), "collateral_repair_by_source": debt,
        "worst_collateral_repair": worst,
        "initial_reset_cost": len(cuts) * reset_cost,
        "objective": worst + len(cuts) * reset_cost,
    }


def plan(tasks, reset_cost, max_resets=None):
    """Exact finite enumerator, not a scalable optimizer or hardness result.

    A scalar best-prefix DP is unsound for this objective: collateral costs for
    each source accumulate across segments. Enumerating <= 2**15 partitions
    preserves the full vector. Ties use lower worst debt, fewer resets, then cuts.
    """
    _validate(tasks, (), reset_cost)
    if max_resets is None:
        max_resets = len(tasks) - 1
    if type(max_resets) is not int or not 0 <= max_resets < len(tasks):
        raise ValueError("max_resets outside queued-task range")
    best = None
    considered = 0
    for count in range(max_resets + 1):
        for cuts in combinations(range(1, len(tasks)), count):
            result = score(tasks, cuts, reset_cost)
            key = (result["objective"], result["worst_collateral_repair"], count, cuts)
            considered += 1
            if best is None or key < best[0]:
                best = (key, result)
    return {**best[1], "partitions_considered": considered,
            "max_resets": max_resets}


def baseline_plans(tasks, reset_cost):
    """Same queue, costs and capture granularity. No event oracle."""
    _validate(tasks, (), reset_cost)
    source_cuts = tuple(i for i in range(1, len(tasks))
                        if tasks[i].source != tasks[i - 1].source)
    choices = {
        "reset_each": tuple(range(1, len(tasks))),
        "source_boundary": source_cuts,
        "fixed_pairs": tuple(range(2, len(tasks), 2)),
        "reactive_only": (),
    }
    rows = {name: score(tasks, cuts, reset_cost) for name, cuts in choices.items()}
    rows["minimax"] = plan(tasks, reset_cost)
    return rows
