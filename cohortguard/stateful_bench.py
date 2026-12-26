"""Preregistered 60-case larger-state screening; no novelty/production claim."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import platform
import random
import statistics
import sys
import time

from .process_runner import ProcessRunner
from .recovery import Task
from .recovery_bench import run_case, source_hashes
from .report_fixture import CONTROL_BYTES, compute_report, make_fixture
from .stateful_plan import plan, score


def screening_queue():
    return [Task(str(i), source, work) for i, (source, work) in
            enumerate(zip("ABCABC", (1, 8, 1, 1, 8, 1)))]


def calibrate(engine, state_kib, path):
    samples = []
    with ProcessRunner(engine, path, state_kib=state_kib) as runner:
        startup = runner.startup_ms
        for work in (1, 8):
            for index in range(5):
                source = f"PUBLIC-{index}"
                task = Task("calibration", source, work)
                expected = compute_report(make_fixture(source, state_kib), work)
                cold = runner.task(task)
                warm = runner.task(task)
                if (cold["payload"]["value"] != expected or warm["payload"]["value"] != expected
                        or not cold["source_materialized"] or warm["source_materialized"]):
                    raise AssertionError("calibration did not match materialization/reuse contract")
                reset_ms = runner.reset()
                samples.append({"work": work, "source": source,
                    "cold_total_ms": cold["wall_ms"], "warm_total_ms": warm["wall_ms"],
                    "materialization_wall_ms": cold["materialization_wall_ms"],
                    "materialization_cpu_ms": cold["materialization_cpu_ms"],
                    "reset_ms": reset_ms})
    return {"startup_ms": startup, "samples": samples,
            "scan_costs_ms": {str(work): statistics.median(s["warm_total_ms"] for s in samples
                                                           if s["work"] == work) for work in (1, 8)},
            "materialize_cost_ms": statistics.median(s["materialization_wall_ms"] for s in samples),
            "reset_cost_ms": statistics.median(s["reset_ms"] for s in samples),
            "scope": "five cold/warm pairs per work value; reset calibration has one retained source"}


def freeze_plans(tasks, calibration):
    scans = {int(k): v for k, v in calibration["scan_costs_ms"].items()}
    materialize = calibration["materialize_cost_ms"]
    reset = calibration["reset_cost_ms"]
    choices = {"reset_each": tuple(range(1, len(tasks))),
               "source_boundary": tuple(i for i in range(1, len(tasks))
                                        if tasks[i].source != tasks[i-1].source),
               "fixed_pairs": tuple(range(2, len(tasks), 2)), "reactive_only": ()}
    result = {}
    for name, cuts in choices.items():
        started = time.perf_counter()
        row = score(tasks, cuts, scans, materialize, reset)
        result[name] = {**row, "planning_ms": (time.perf_counter()-started)*1000}
    started = time.perf_counter()
    row = plan(tasks, scans, materialize, reset)
    result["minimax"] = {**row, "planning_ms": (time.perf_counter()-started)*1000}
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    output = Path(args.output)
    if output.exists():
        raise ValueError("screening output must be fresh")
    output.mkdir(parents=True)
    report = {"experiment": "stateful-screening-2026-12-26", "expected_cases": 60,
        "platform": platform.platform(), "python": sys.version,
        "cpu_affinity": sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
        "source_sha256": source_hashes(), "profiles_kib_per_source": [0, 256, 2048],
        "control_effective_bytes": CONTROL_BYTES, "repeats": 1,
        "groundhog": "excluded: unresolved integration; not modeled or substituted",
        "scope": "honest source-dependent synthetic report performance and SQLite effects",
        "memory_metrics": "payload bytes and worker high-water RSS; not whole-system memory",
        "calibrations": {}, "cases": [], "failures": []}

    def checkpoint():
        temp = output / "results.partial.tmp"
        temp.write_text(json.dumps(report, indent=2)+"\n")
        temp.replace(output / "results.partial.json")

    def journal(row):
        with (output / "cases.jsonl").open("a") as stream:
            stream.write(json.dumps(row)+"\n")
            stream.flush()
            os.fsync(stream.fileno())

    checkpoint()
    tasks = screening_queue()
    for profile_index, size in enumerate(report["profiles_kib_per_source"]):
        # Alternate engine order across profiles; compare policies within each
        # profile/engine, not as pooled cross-machine or cross-profile speedups.
        engines = ("exec", "fork") if profile_index % 2 == 0 else ("fork", "exec")
        for engine in engines:
            group = f"{engine}-{size}kib"
            try:
                calibration = calibrate(engine, size, output / "calibration" / group)
            except Exception as error:
                report["failures"].append({"group": group, "stage": "calibration", "error": repr(error)})
                checkpoint()
                continue
            report["calibrations"][group] = calibration
            plans = freeze_plans(tasks, calibration)  # no future event supplied
            cases = [(event, changes, policy, selected)
                     for event, changes in (("unchanged", []), ("late_A", [(6, "A", "after_capture")]))
                     for policy, selected in plans.items()]
            random.Random(20261226 + profile_index).shuffle(cases)
            for event, changes, policy, selected in cases:
                case_id = f"{group}-{event}-{policy}"
                identity = {"case_id": case_id, "engine": engine,
                            "state_kib": size, "event": event, "policy": policy}
                journal({**identity, "status": "started"})
                try:
                    observed = run_case(tasks, changes, selected, engine,
                                        output / "cases" / case_id, state_kib=size)
                except Exception as error:
                    failure = {**identity, "status": "failed", "error": repr(error)}
                    report["failures"].append(failure)
                    journal(failure)
                else:
                    row = {**identity, "status": "completed", **observed}
                    report["cases"].append(row)
                    journal(row)
                checkpoint()
            print(f"{group}: completed screening group", flush=True)
    report["source_unchanged"] = report["source_sha256"] == source_hashes()
    if not report["source_unchanged"]:
        report["failures"].append({"stage": "source_verification", "error": "source changed during screening"})
    grouped = defaultdict(list)
    for row in report["cases"]:
        grouped[(row["state_kib"], row["engine"], row["policy"])].append(row)
    report["summary"] = [{"state_kib": size, "engine": engine, "policy": policy,
        "completed_cases": len(rows), "allowed_tasks": sum(r["allowed_tasks"] for r in rows),
        "committed": sum(r["committed"] for r in rows),
        "forbidden_effects": sum(r["forbidden_effects"] for r in rows),
        "preserved": sum(r["preserved"] for r in rows), "repaired": sum(r["repaired"] for r in rows),
        "resets": sum(r["resets"] for r in rows), "materializations": sum(r["materializations"] for r in rows),
        "mean_post_start_ms": statistics.mean(r["post_start_ms_including_planning"] for r in rows),
        "max_retained_payload_bytes": max(r["retained_payload_peak_bytes"] for r in rows),
        "max_worker_rss_kib": max(r["worker_peak_rss_kib"] for r in rows)}
        for (size, engine, policy), rows in sorted(grouped.items())]
    report["complete"] = not report["failures"] and len(report["cases"]) == report["expected_cases"]
    (output / "results.json").write_text(json.dumps(report, indent=2)+"\n")
    checkpoint()
    print(json.dumps({"complete": report["complete"], "cases": len(report["cases"]),
                      "failures": len(report["failures"])}))
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
