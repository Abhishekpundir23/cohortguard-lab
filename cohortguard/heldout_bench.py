"""Frozen 648-case descriptive holdout; see research/heldout-plan.md."""

import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import statistics
import sys
import time

from .recovery import Task
from .recovery_bench import run_case, source_hashes
from .stateful_bench import calibrate, freeze_plans
from .threshold_plan import plan as threshold_plan


ENGINES = ("exec", "fork")
POLICIES = ("minimax", "threshold", "reactive_only", "reset_each",
            "source_boundary", "fixed_pairs")
REPEATS = 3
STATE_KIB = 2048
SEED = 2026122617


def heldout_queues():
    specs = {
        "clustered": ("AABBCC", (1, 8, 1, 8, 1, 8)),
        "reordered": ("CABCAB", (8, 1, 1, 1, 8, 1)),
        "repeated": ("ABACBC", (1, 1, 8, 1, 1, 8)),
    }
    return {name: [Task(str(i), source, work)
                   for i, (source, work) in enumerate(zip(sources, works))]
            for name, (sources, works) in specs.items()}


def heldout_events():
    return {
        "unchanged": [],
        "late_A": [(6, "A", "after_capture")],
        "late_B": [(6, "B", "after_capture")],
        "late_C": [(6, "C", "after_capture")],
        "mid_A": [(3, "A", "before_capture")],
        "two_changes": [(2, "A", "after_capture"), (4, "B", "after_capture")],
    }


def all_plans(tasks, calibration):
    # Policy interfaces have no event argument. Original five policies are
    # unchanged; include threshold validation/scoring in measured planning.
    result = freeze_plans(tasks, calibration)
    started = time.perf_counter()
    row = threshold_plan(tasks,
                         {int(k): v for k, v in calibration["scan_costs_ms"].items()},
                         calibration["materialize_cost_ms"], calibration["reset_cost_ms"])
    result["threshold"] = {**row, "planning_ms": (time.perf_counter()-started)*1000}
    return result


def case_schedule():
    schedule = []
    for repeat in range(REPEATS):
        rng = random.Random(SEED + repeat)
        blocks = [(engine, queue, event) for engine in ENGINES
                  for queue in heldout_queues() for event in heldout_events()]
        rng.shuffle(blocks)
        for block_index, (engine, queue, event) in enumerate(blocks):
            policies = list(POLICIES)
            rng.shuffle(policies)
            for policy in policies:
                schedule.append({"case_id": f"{engine}-{repeat}-{queue}-{event}-{policy}",
                                 "engine": engine, "repeat": repeat, "queue": queue,
                                 "event": event, "policy": policy,
                                 "block_index": block_index, "state_kib": STATE_KIB})
    return schedule


def summarize(cases, schedule):
    """Keep missing pairs visible; never collapse failures into a timing win."""
    expected = {row["case_id"]: row for row in schedule}
    if len(expected) != len(schedule):
        raise ValueError("duplicate scheduled case")
    observed = {}
    grouped = defaultdict(list)
    for row in cases:
        case_id = row["case_id"]
        if case_id not in expected or case_id in observed:
            raise ValueError("unknown or duplicate observed case")
        for key in ("engine", "repeat", "queue", "event", "policy"):
            if row[key] != expected[case_id][key]:
                raise ValueError("observed identity differs from scheduled case")
        for key in ("post_start_ms_including_planning", "wall_ms_including_planning_startup_and_store"):
            if not 0 < row[key] < float("inf"):
                raise ValueError("invalid observed completion time")
        observed[case_id] = row
        grouped[(row["engine"], row["queue"], row["event"], row["policy"])].append(row)

    groups = []
    for (engine, queue, event, policy), rows in sorted(grouped.items()):
        times = [r["post_start_ms_including_planning"] for r in rows]
        groups.append({"engine": engine, "queue": queue, "event": event, "policy": policy,
                       "completed_repeats": len(rows), "expected_repeats": REPEATS,
                       "median_post_start_ms": statistics.median(times),
                       "min_post_start_ms": min(times), "max_post_start_ms": max(times),
                       "median_full_ms": statistics.median(
                           r["wall_ms_including_planning_startup_and_store"] for r in rows),
                       **{key: sum(r[key] for r in rows) for key in (
                           "allowed_tasks", "committed", "preserved", "repaired",
                           "canceled", "forbidden_effects", "resets", "materializations")}})

    pairs = []
    for engine in ENGINES:
        for queue in heldout_queues():
            for event in heldout_events():
                for baseline in POLICIES[1:]:
                    values = []
                    missing = []
                    for repeat in range(REPEATS):
                        prefix = f"{engine}-{repeat}-{queue}-{event}-"
                        a, b = observed.get(prefix+"minimax"), observed.get(prefix+baseline)
                        if a is None or b is None:
                            missing.append(repeat)
                            continue
                        values.append({"repeat": repeat,
                            "candidate_ms": a["post_start_ms_including_planning"],
                            "baseline_ms": b["post_start_ms_including_planning"],
                            "ratio": a["post_start_ms_including_planning"] / b["post_start_ms_including_planning"],
                            "same_cuts": a["plan"]["cuts"] == b["plan"]["cuts"],
                            "candidate_preserved": a["preserved"], "baseline_preserved": b["preserved"],
                            "candidate_repaired": a["repaired"], "baseline_repaired": b["repaired"]})
                    pairs.append({"engine": engine, "queue": queue, "event": event,
                                  "baseline": baseline, "pairs": values,
                                  "missing_repeats": missing,
                                  "median_ratio": statistics.median(p["ratio"] for p in values) if values else None})
    return {"groups": groups, "paired_comparisons": pairs,
            "missing_cases": sorted(set(expected)-set(observed))}


def execute(output, *, runner=run_case, calibrator=calibrate):
    """Run fixed observations; injectable I/O supports evidence-failure tests."""
    output = Path(output)
    if output.exists():
        raise ValueError("holdout output must be fresh")
    output.mkdir(parents=True)
    started = time.perf_counter()
    queues, events = heldout_queues(), heldout_events()
    manifest = source_hashes()
    report = {"experiment": "heldout-reset-threshold-2026-12-26",
              "platform": platform.platform(), "python": sys.version,
              "cpu_affinity": sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
              "source_sha256": manifest, "expected_cases": 648, "expected_authorized_reports": 2592,
              "repeats": REPEATS, "state_kib": STATE_KIB,
              "scope": "honest synthetic reports and real SQLite effects; no containment or novelty claim",
              "groundhog": "excluded: existing real integration unresolved; no substitution",
              "plan_visibility": "queue/calibration only; all plans frozen before case schedule execution",
              "calibrations": {}, "plans": {}, "cases": [], "failures": []}

    def write_json(path, value):
        temp = path.with_suffix(path.suffix+".tmp")
        temp.write_text(json.dumps(value, indent=2)+"\n")
        temp.replace(path)

    def checkpoint():
        write_json(output/"results.partial.json", report)

    def journal(row):
        with (output/"cases.jsonl").open("a") as stream:
            stream.write(json.dumps(row)+"\n")
            stream.flush()
            os.fsync(stream.fileno())

    checkpoint()
    try:
        for engine in ENGINES:
            calibration = calibrator(engine, STATE_KIB, output/"calibration"/engine)
            report["calibrations"][engine] = calibration
            report["plans"][engine] = {name: all_plans(tasks, calibration) for name, tasks in queues.items()}
            checkpoint()
    except Exception as error:
        report["failures"].append({"stage": "calibration_or_planning", "error": repr(error)})
    schedule = case_schedule()  # no event identity reached a planning function
    if len(schedule) != 648 or len({row["case_id"] for row in schedule}) != 648:
        raise AssertionError("frozen matrix must contain exactly 648 unique cases")
    write_json(output/"schedule.json", schedule)
    if not report["failures"]:
        frozen = output/"frozen-plans.json"
        write_json(frozen, {"calibrations": report["calibrations"], "plans": report["plans"]})
        report["frozen_plans_sha256"] = hashlib.sha256(frozen.read_bytes()).hexdigest()
        checkpoint()
        for index, identity in enumerate(schedule):
            journal({**identity, "status": "started"})
            fatal = False
            try:
                if manifest != source_hashes():
                    raise RuntimeError("source changed during holdout")
                row = runner(queues[identity["queue"]], events[identity["event"]],
                             report["plans"][identity["engine"]][identity["queue"]][identity["policy"]],
                             identity["engine"], output/"cases"/identity["case_id"], state_kib=STATE_KIB)
                revoked = {event[1] for event in events[identity["event"]]}
                authorized = sum(task.source not in revoked for task in queues[identity["queue"]])
                if (row["forbidden_effects"] or row["committed"] != authorized
                        or row["allowed_tasks"] != authorized
                        or row["preserved"] + row["repaired"] != row["committed"]
                        or row["committed"] + row["canceled"] != len(queues[identity["queue"]])):
                    raise AssertionError("authorization/completion contract violated")
            except Exception as error:
                failure = {**identity, "status": "failed", "error": repr(error)}
                report["failures"].append(failure)
                journal(failure)
                fatal = isinstance(error, (AssertionError, RuntimeError, OSError, TimeoutError))
            else:
                completed = {**identity, "status": "completed", **row}
                report["cases"].append(completed)
                journal(completed)
            checkpoint()
            if fatal:
                report["aborted"] = "contract, source-integrity or infrastructure failure"
                break
            if (index+1) % 18 == 0:
                print(f"Processed {index+1}/{len(schedule)} scheduled cases", flush=True)
    report["source_unchanged"] = manifest == source_hashes()
    if not report["source_unchanged"]:
        report["failures"].append({"stage": "source_verification", "error": "source changed"})
    try:
        report["summary"] = summarize(report["cases"], schedule)
    except ValueError as error:
        report["failures"].append({"stage": "summary_validation", "error": repr(error)})
        report["summary"] = {"error": "invalid observation identity or timing; inspect raw cases"}
    report["total_driver_wall_ms"] = (time.perf_counter()-started)*1000
    report["complete"] = not report["failures"] and len(report["cases"]) == report["expected_cases"]
    if report["complete"] and sum(row["committed"] for row in report["cases"]) != 2592:
        raise AssertionError("complete matrix must have 2592 authorized effects")
    checkpoint()
    write_json(output/"results.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    report = execute(args.output)
    print(json.dumps({"complete": report["complete"], "cases": len(report["cases"]),
                      "failures": len(report["failures"])}))
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
