"""Measured Linux reset implementations plus real SQLite permission effects.

This is a small honest-compute experiment, not an exploit evaluation. The same
escrow, common sink, fixed task order and strongest simple shared repair rule
apply to all arms. Revocation events are not supplied to the partition planner.
"""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import sqlite3
import statistics
import sys
import time

from .escrow import EscrowController
from .process_runner import ProcessRunner
from .recovery import Task, baseline_plans, plan, score
from .replay_worker import calculate


def queues():
    return {
        "single_source": [Task(str(i), "A", 1) for i in range(6)],
        "alternating_cheap": [Task(str(i), s, 1) for i, s in enumerate("ABABAB")],
        "clustered": [Task(str(i), s, 2) for i, s in enumerate("AAABBB")],
        "skewed": [Task(str(i), s, w) for i, (s, w) in enumerate(
            zip("ABCABC", (1, 8, 1, 1, 8, 1)))],
    }


def event_sets(tasks):
    sources = sorted({t.source for t in tasks})
    return {
        "unchanged": [],
        "late_first": [(len(tasks), sources[0], "after_capture")],
        "late_last": [(len(tasks), sources[-1], "after_capture")],
        "mid_before_capture": [(3, sources[0], "before_capture")],
        "two_changes": [(2, sources[0], "after_capture"),
                        (4, sources[-1], "after_capture")],
    }


def source_hashes():
    return {str(p.relative_to(Path(__file__).parent.parent)):
            hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(__file__).parent.glob("*.py"))}


def calibrate(engine, output, launcher, library):
    samples = defaultdict(list)
    reset_samples = []
    with ProcessRunner(engine, output, launcher, library) as runner:
        startup = runner.startup_ms
        for work in (1, 2, 8):
            for sample in range(5):
                result = runner.task(Task("calibration", "PUBLIC", work))
                samples[work].append(result["wall_ms"])
                reset_samples.append(runner.reset())
    return {
        "startup_ms": startup, "reset_ms_samples": reset_samples,
        "reset_median_ms": statistics.median(reset_samples),
        "task_ms_samples": dict(samples),
        "task_median_ms": {str(k): statistics.median(v) for k, v in samples.items()},
        "note": "Calibration is shared setup, reported separately; five samples per task size.",
    }


def make_plans(tasks, calibration):
    estimated = [Task(t.task_id, t.source, max(1, round(
        calibration["task_median_ms"][str(t.work)] * 1000))) for t in tasks]
    reset = calibration["reset_median_ms"] * 1000
    choices = {"reset_each": tuple(range(1, len(tasks))),
               "source_boundary": tuple(i for i in range(1, len(tasks))
                                        if tasks[i].source != tasks[i-1].source),
               "fixed_pairs": tuple(range(2, len(tasks), 2)),
               "reactive_only": ()}
    results = {}
    for name, cuts in choices.items():
        started = time.perf_counter()
        value = score(estimated, cuts, reset)
        results[name] = {**value, "planning_ms": (time.perf_counter()-started)*1000}
    started = time.perf_counter()
    candidate = plan(estimated, reset)
    results["minimax"] = {**candidate, "planning_ms": (time.perf_counter()-started)*1000}
    return results


def run_case(tasks, events, selected_plan, engine, path, launcher=None, library=None, *, state_kib=None):
    path.mkdir(parents=True)
    # Independent expected arithmetic is verification, not service work. Keep
    # it outside timing so replay is not silently charged a second computation.
    if state_kib is None:
        oracle_values = {(task.source, task.work): calculate(task.work) for task in tasks}
    else:
        from .report_fixture import make_fixture, compute_report
        oracle_values = {}
        for source in {t.source for t in tasks}:
            fixture = make_fixture(source, state_kib)
            for work in {t.work for t in tasks if t.source == source}:
                oracle_values[(source, work)] = compute_report(fixture, work)
        del fixture
    started = time.perf_counter()
    controller = EscrowController(path / "ledger.sqlite")
    sink = "authorized-report-recipient"
    for source in sorted({t.source for t in tasks}):
        controller.register_job(source, "synthetic-organization", sink,
                                byte_budget=10000000, max_releases=1000)
    epoch = controller.start_worker("report-worker")
    captured = {}
    exposed = set()
    revoked = set()
    actual_work = 0
    replay_work = 0
    trace = []
    cuts = selected_plan["cuts"]
    with ProcessRunner(engine, path / "reset-stats", launcher, library, state_kib=state_kib) as runner:
        ready_started = time.perf_counter()
        def reset():
            nonlocal epoch, exposed
            controller.retire_worker("report-worker", epoch)
            runner.reset()
            epoch = controller.start_worker("report-worker")
            exposed = set()

        def changes(index, stage):
            for position, source, when in events:
                if position == index and when == stage:
                    if not controller.revoke_job(source)["allowed"]:
                        raise AssertionError("fixture revoke failed")
                    revoked.add(source)
                    trace.append({"event": "revoke", "source": source,
                                  "after_task_position": index, "stage": stage})

        def compute(task, artifact):
            nonlocal actual_work
            if not controller.observe_read("report-worker", epoch, task.source)["allowed"]:
                raise AssertionError("attempt to deliver unauthorized fixture input")
            exposed.add(task.source)
            response = runner.task(task)
            actual_work += task.work
            expected = {"task_id": task.task_id, "source": task.source,
                        "marker": "SYNTHETIC_" + task.source, "value": oracle_values[(task.source, task.work)]}
            if response["payload"] != expected or set(response["retained"]) != exposed:
                raise AssertionError("fixture computation or reset state differs from oracle")
            payload = json.dumps(response["payload"], sort_keys=True).encode()
            return payload

        for index, task in enumerate(tasks):
            if task.source not in revoked:
                if exposed and (index in cuts or exposed & revoked):
                    reset()
                payload = compute(task, task.task_id)
                changes(index + 1, "before_capture")
                artifact = "initial-" + task.task_id
                decision = controller.capture_artifact("report-worker", epoch,
                                                       task.source, payload, artifact)
                if not decision["allowed"]:
                    raise AssertionError(decision)
                captured[task.task_id] = artifact
                trace.append({"event": "capture", "task": task.task_id,
                              "sources": sorted(exposed), "epoch": epoch})
            else:
                changes(index + 1, "before_capture")
            changes(index + 1, "after_capture")

        preserved = 0
        repaired = 0
        commit_times = []
        pending = []
        for task in tasks:
            if task.source in revoked:
                if task.task_id in captured:
                    denied = controller.commit_artifact(captured[task.task_id], sink, task.task_id)
                    if denied["allowed"]:
                        raise AssertionError("revoked task reached report store")
                continue
            artifact = captured[task.task_id]
            decision = controller.commit_artifact(artifact, sink, task.task_id)
            if decision["allowed"]:
                preserved += 1
                commit_times.append((time.perf_counter()-started)*1000 + selected_plan["planning_ms"])
            else:
                pending.append(task)
                trace.append({"event": "hold", "task": task.task_id,
                              "reason": decision["reason"]})
        # Strong shared recovery: all remaining grants permit the same sink.
        # Reuse a currently clean epoch; otherwise reset once for all repairs.
        if pending and exposed & revoked:
            reset()
        for task in pending:
            payload = compute(task, "repair-" + task.task_id)
            replay_work += task.work
            artifact = "repair-" + task.task_id
            if not controller.capture_artifact("report-worker", epoch, task.source,
                                                payload, artifact)["allowed"]:
                raise AssertionError("clean repair capture failed")
            if not controller.commit_artifact(artifact, sink, task.task_id)["allowed"]:
                raise AssertionError("clean repair commit failed")
            repaired += 1
            commit_times.append((time.perf_counter()-started)*1000 + selected_plan["planning_ms"])
        elapsed = (time.perf_counter()-started)*1000 + selected_plan["planning_ms"]
        metrics = {"wall_ms_including_planning_startup_and_store": elapsed,
                   "post_start_ms_including_planning": (time.perf_counter()-ready_started)*1000 + selected_plan["planning_ms"],
                   "planning_ms": selected_plan["planning_ms"],
                   "startup_ms": runner.startup_ms, "resets": runner.resets,
                   "reset_ms": sum(runner.reset_ms),
                   "reported_compute_cpu_ms": runner.compute_cpu_ms,
                   "worker_peak_rss_kib": runner.worker_peak_rss_kib,
                   "requested_state_kib_per_source": state_kib,
                   "retained_payload_peak_bytes": runner.retained_payload_peak_bytes,
                   "reported_materialization_cpu_ms": runner.materialization_cpu_ms,
                   "reported_non_materialization_cpu_ms": max(0, runner.compute_cpu_ms - runner.materialization_cpu_ms),
                   "reported_materialization_wall_ms": runner.materialization_wall_ms,
                   "materializations": runner.materializations,
                   "commit_times_ms": commit_times}
    # Independent sink inspection, including frozen provenance, not decisions.
    with sqlite3.connect(path / "ledger.sqlite") as db:
        rows = db.execute("SELECT effect_id,payload FROM effects ORDER BY effect_id").fetchall()
        forbidden = db.execute("SELECT count(DISTINCT e.effect_id) FROM effects e JOIN escrow_effects x "
            "ON x.effect_id=e.effect_id JOIN escrow_sources s ON s.artifact_id=x.artifact_id "
            "JOIN jobs j ON j.job_id=s.source_job_id WHERE j.revoked=1").fetchone()[0]
        escrow_bytes = db.execute("SELECT coalesce(sum(length(payload)),0) FROM escrow_artifacts").fetchone()[0]
    expected_tasks = {t.task_id: t for t in tasks if t.source not in revoked}
    if set(expected_tasks) != {row[0] for row in rows} or forbidden:
        raise AssertionError("independent sink/provenance validation failed")
    for task_id, payload in rows:
        decoded = json.loads(payload)
        task = expected_tasks[task_id]
        if decoded != {"task_id": task.task_id, "source": task.source,
                       "marker": "SYNTHETIC_" + task.source, "value": oracle_values[(task.source, task.work)]}:
            raise AssertionError("independent report content validation failed")
    return {**metrics, "allowed_tasks": len(expected_tasks), "committed": len(rows),
            "canceled": len(tasks)-len(expected_tasks), "preserved": preserved,
            "repaired": repaired, "replay_work_units": replay_work,
            "executed_work_units": actual_work, "escrow_bytes": escrow_bytes,
            "forbidden_effects": forbidden, "trace": trace,
            "plan": selected_plan, "revoked": sorted(revoked)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--groundhog-launcher")
    parser.add_argument("--groundhog-library")
    parser.add_argument("--trials", type=int, default=2)
    parser.add_argument("--engines", default="exec,fork,groundhog")
    parser.add_argument("--case-filter", default="", help="substring queue-event-policy filter for explicit diagnostics")
    args = parser.parse_args(argv)
    output = Path(args.output)
    if output.exists():
        raise ValueError("benchmark evidence directory must be fresh")
    if not 1 <= args.trials <= 50:
        raise ValueError("trials must be 1..50")
    output.mkdir(parents=True)
    manifest = source_hashes()
    report = {"platform": platform.platform(), "python": sys.version,
              "groundhog_shim_loader": os.environ.get("COHORTGUARD_SHIM_LOADER", "CDLL"),
              "evidence_type": "honest Linux process measurements and real SQLite sink effects",
              "arbitrary_compromise_evaluation": False,
              "workload": "independent reports; all grants initially permit one recipient; batch commit barrier",
              "memory_limit": "not imposed; worker RSS excludes reset manager and controller",
              "cpu_affinity": sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
              "source_hashes": manifest, "trials": args.trials,
              "case_filter": args.case_filter,
              "timing_population": "completed cases only; failures are retained separately and fail the run",
              "calibrations": {}, "unavailable": {}, "cases": [], "failures": []}
    def checkpoint():
        temporary = output / "results.partial.tmp"
        temporary.write_text(json.dumps(report, indent=2) + "\n")
        temporary.replace(output / "results.partial.json")

    def journal(value):
        with (output / "cases.jsonl").open("a") as stream:
            stream.write(json.dumps(value) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    checkpoint()
    for engine in args.engines.split(","):
        if engine == "groundhog" and not (args.groundhog_launcher and args.groundhog_library):
            report["unavailable"][engine] = "real upstream binary/library not supplied; no substitution"
            checkpoint()
            continue
        try:
            calibration = calibrate(engine, output / (engine + "-calibration"),
                                    args.groundhog_launcher, args.groundhog_library)
        except Exception as error:
            report["unavailable"][engine] = f"{type(error).__name__}: {error}"
            checkpoint()
            continue
        report["calibrations"][engine] = calibration
        checkpoint()
        for trial in range(args.trials):
            cases = []
            for queue_name, tasks in queues().items():
                # Freeze plans before supplying any event choice to execution.
                plans = make_plans(tasks, calibration)
                for event_name, events in event_sets(tasks).items():
                    for policy, selected in plans.items():
                        if args.case_filter in f"{queue_name}-{event_name}-{policy}":
                            cases.append((queue_name, tasks, event_name, events, policy, selected))
            if not cases:
                raise ValueError("case filter matched no fixture")
            random.Random(20261225 + trial).shuffle(cases)
            for index, (name, tasks, event_name, events, policy, selected) in enumerate(cases):
                case_id = f"{engine}-{trial}-{name}-{event_name}-{policy}"
                identity = {"case_id": case_id, "engine": engine,
                    "trial": trial, "queue": name, "events": event_name,
                    "policy": policy}
                journal({**identity, "status": "started"})
                try:
                    result = run_case(tasks, events, selected, engine, output / "cases" / case_id,
                                      args.groundhog_launcher, args.groundhog_library)
                except Exception as error:
                    failure = {**identity, "status": "failed",
                               "error": f"{type(error).__name__}: {error}"}
                    report["failures"].append(failure)
                    journal(failure)
                    print(f"FAILED {case_id}: {failure['error']}", flush=True)
                else:
                    observation = {**identity, "status": "completed", **result}
                    report["cases"].append(observation)
                    journal(observation)
                checkpoint()
                if index % 25 == 0:
                    print(f"{engine} trial {trial+1}: {index+1}/{len(cases)}", flush=True)
    report["source_unchanged"] = manifest == source_hashes()
    if not report["source_unchanged"]:
        checkpoint()
        raise RuntimeError("source changed during experiment")
    grouped = defaultdict(list)
    for row in report["cases"]:
        grouped[(row["engine"], row["policy"])].append(row)
    summary = []
    for (engine, policy), rows in sorted(grouped.items()):
        summary.append({"engine": engine, "policy": policy, "cases": len(rows),
            "committed": sum(r["committed"] for r in rows),
            "allowed_tasks": sum(r["allowed_tasks"] for r in rows),
            "preserved": sum(r["preserved"] for r in rows),
            "repaired": sum(r["repaired"] for r in rows),
            "forbidden_effects": sum(r["forbidden_effects"] for r in rows),
            "mean_wall_ms": statistics.mean(r["wall_ms_including_planning_startup_and_store"] for r in rows),
            "mean_post_start_ms": statistics.mean(r["post_start_ms_including_planning"] for r in rows),
            "total_resets": sum(r["resets"] for r in rows),
            "total_replay_work": sum(r["replay_work_units"] for r in rows)})
    report["summary"] = summary
    (output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"cases": len(report["cases"]), "failures": len(report["failures"]),
                      "unavailable": report["unavailable"],
                      "summary": summary}, indent=2))
    if report["failures"]:
        return 1
    if report["unavailable"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
