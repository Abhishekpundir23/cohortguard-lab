#!/usr/bin/env python3
"""Read-only, independent audit of a completed frozen 648-case holdout.

Does not import the benchmark, controller, report generator, or planner. Run only
after results.json exists and declares completion. Source hashes are integrity
bindings, not a security or cryptographic-primitive evaluation.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
import sqlite3
import statistics
import sys


QUEUES = {
    "clustered": ("AABBCC", (1, 8, 1, 8, 1, 8)),
    "reordered": ("CABCAB", (8, 1, 1, 1, 8, 1)),
    "repeated": ("ABACBC", (1, 1, 8, 1, 1, 8)),
}
EVENTS = {
    "unchanged": [],
    "late_A": [(6, "A", "after_capture")],
    "late_B": [(6, "B", "after_capture")],
    "late_C": [(6, "C", "after_capture")],
    "mid_A": [(3, "A", "before_capture")],
    "two_changes": [(2, "A", "after_capture"), (4, "B", "after_capture")],
}
ENGINES = ("exec", "fork")
POLICIES = ("minimax", "threshold", "reactive_only", "reset_each",
            "source_boundary", "fixed_pairs")
SIZE = 2048 * 1024
SINK = "authorized-report-recipient"


class AuditFailure(Exception):
    pass


def require(condition, message):
    if not condition:
        raise AuditFailure(message)


def number_equal(observed, expected, label):
    require(isinstance(observed, (int, float)) and not isinstance(observed, bool),
            f"{label}: nonnumeric value")
    require(math.isfinite(observed) and math.isclose(observed, expected, rel_tol=1e-12, abs_tol=1e-9),
            f"{label}: numeric mismatch")


def json_read(path):
    return json.loads(path.read_text())


def fixed_schedule():
    # Protocol, independently specified here; no production helper is imported.
    order = []
    for repeat in range(3):
        rng = random.Random(2026122617 + repeat)
        blocks = [(engine, queue, event) for engine in ENGINES
                  for queue in QUEUES for event in EVENTS]
        rng.shuffle(blocks)
        for block_index, (engine, queue, event) in enumerate(blocks):
            policies = list(POLICIES)
            rng.shuffle(policies)
            for policy in policies:
                order.append({"case_id": f"{engine}-{repeat}-{queue}-{event}-{policy}",
                              "engine": engine, "repeat": repeat, "queue": queue,
                              "event": event, "policy": policy,
                              "block_index": block_index, "state_kib": 2048})
    return order


def expected_payload(task_id, source, passes):
    # A/B/C are one-byte ASCII labels. The recipe permutes all integers 0..63
    # once per 64-byte tile. Arithmetic-series and interval counts therefore
    # determine all aggregates without calling the worker or allocating data.
    low = ord(source) % 128 + 1
    high = low + 63
    copies = SIZE // 64
    total = ((low + high) * 64 // 2) * copies
    histogram = [max(0, min(high, 32*k + 31) - max(low, 32*k) + 1) * copies
                 for k in range(8)]
    return {"task_id": task_id, "source": source, "marker": "SYNTHETIC_" + source,
            "value": {"source": source, "requested_state_kib": 2048,
                      "byte_count": SIZE, "passes": passes, "sum": total,
                      "min": low, "max": high, "histogram": histogram,
                      "work_total": total * passes, "logical_bytes_processed": SIZE * passes}}


def expected_execution(queue, event, cuts):
    """Small symbolic replay of trusted exposure/capture/recovery semantics."""
    sources, works = QUEUES[queue]
    epoch, reads, revoked = 1, set(), set()
    exposures, artifacts, effects, trace = set(), {}, {}, []
    initial = {}
    materializations = actual_work = replay_work = peak_sources = 0

    def reset():
        nonlocal epoch, reads
        epoch += 1
        reads = set()

    def deliver(i, name):
        nonlocal materializations, actual_work, peak_sources
        source = sources[i]
        require(source not in revoked, "audit simulation attempted revoked input")
        materializations += int(source not in reads)
        reads.add(source)
        peak_sources = max(peak_sources, len(reads))
        actual_work += works[i]
        exposures.add(("report-worker", epoch, source))
        artifacts[name] = {"task_id": str(i), "source": source, "epoch": epoch,
                           "origins": set(reads), "payload": expected_payload(str(i), source, works[i])}

    def changes(position, stage):
        for when, source, hook in EVENTS[event]:
            if (position, stage) == (when, hook):
                revoked.add(source)
                trace.append({"event": "revoke", "source": source,
                              "after_task_position": position, "stage": stage})

    for i, source in enumerate(sources):
        if source not in revoked:
            if reads and (i in cuts or reads & revoked):
                reset()
            name = "initial-" + str(i)
            deliver(i, name)
            changes(i+1, "before_capture")
            initial[str(i)] = name
            trace.append({"event": "capture", "task": str(i),
                          "sources": sorted(reads), "epoch": epoch})
        else:
            changes(i+1, "before_capture")
        changes(i+1, "after_capture")

    pending = []
    for i, source in enumerate(sources):
        task_id = str(i)
        if source in revoked:
            continue
        name = initial[task_id]
        if artifacts[name]["origins"] & revoked:
            pending.append(i)
            trace.append({"event": "hold", "task": task_id, "reason": "source_revoked"})
        else:
            effects[task_id] = name
    preserved = len(effects)
    if pending and reads & revoked:
        reset()
    for i in pending:
        name = "repair-" + str(i)
        deliver(i, name)
        replay_work += works[i]
        effects[str(i)] = name
    return {"artifacts": artifacts, "effects": effects, "trace": trace,
            "exposures": exposures, "revoked": revoked, "epoch": epoch,
            "preserved": preserved, "repaired": len(pending),
            "resets": epoch-1, "materializations": materializations,
            "executed_work_units": actual_work, "replay_work_units": replay_work,
            "retained_payload_peak_bytes": peak_sources * SIZE}


def audit_ledger(path, identity, row):
    label = identity["case_id"]
    expected = expected_execution(identity["queue"], identity["event"], row["plan"]["cuts"])
    count = len(expected["effects"])
    require(row["revoked"] == sorted(expected["revoked"]), label + ": revoked source mismatch")
    require(row["trace"] == expected["trace"], label + ": logical event/capture trace mismatch")
    require(row["allowed_tasks"] == row["committed"] == count, label + ": completion mismatch")
    require(row["canceled"] == 6-count and row["forbidden_effects"] == 0,
            label + ": cancellation/forbidden count mismatch")
    for key in ("preserved", "repaired", "resets", "materializations", "executed_work_units",
                "replay_work_units", "retained_payload_peak_bytes"):
        require(row[key] == expected[key], label + ": " + key + " mismatch")
    require(row["preserved"] + row["repaired"] == count, label + ": conservation mismatch")
    require(path.is_file(), label + ": missing ledger")
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", label + ": corrupt SQLite")
        require(not db.execute("PRAGMA foreign_key_check").fetchall(), label + ": broken foreign key")
        jobs = {r["job_id"]: dict(r) for r in db.execute("SELECT * FROM jobs")}
        require(set(jobs) == set("ABC"), label + ": grant set mismatch")
        for source, job in jobs.items():
            require(job["revoked"] == int(source in expected["revoked"]), label + ": grant revocation mismatch")
            require(job["destination"] == SINK and job["expires_at"] is None,
                    label + ": grant destination/expiry mismatch")
            require(job["byte_budget"] == 10000000 and job["max_releases"] == 1000,
                    label + ": grant quota mismatch")
        actual_exposures = {tuple(r) for r in db.execute("SELECT worker_id,epoch,source_job_id FROM exposures")}
        require(actual_exposures == expected["exposures"], label + ": epoch exposure mismatch")
        artifacts = {r["artifact_id"]: dict(r) for r in db.execute("SELECT * FROM escrow_artifacts")}
        require(set(artifacts) == set(expected["artifacts"]), label + ": artifact set mismatch")
        source_rows = defaultdict(set)
        for r in db.execute("SELECT artifact_id,source_job_id FROM escrow_sources"):
            source_rows[r["artifact_id"]].add(r["source_job_id"])
        require(set(source_rows) == set(artifacts), label + ": missing/orphan provenance")
        for name, item in artifacts.items():
            want = expected["artifacts"][name]
            require(item["worker_id"] == "report-worker" and item["epoch"] == want["epoch"]
                    and item["job_id"] == want["source"], label + ": artifact binding mismatch")
            require(source_rows[name] == want["origins"] and item["source_count"] == len(want["origins"]),
                    label + ": frozen source set mismatch")
            require(json.loads(item["payload"]) == want["payload"], label + ": aggregate payload mismatch")
        effects = {r["effect_id"]: dict(r) for r in db.execute("SELECT * FROM effects")}
        effect_map = {r["effect_id"]: r["artifact_id"] for r in db.execute("SELECT * FROM escrow_effects")}
        require(set(effects) == set(expected["effects"]) and effect_map == expected["effects"],
                label + ": exact effect identity/binding mismatch")
        charges, releases = Counter(), Counter()
        for task_id, effect in effects.items():
            name = effect_map[task_id]
            artifact = artifacts[name]
            for key in ("worker_id", "epoch", "job_id", "payload"):
                require(effect[key] == artifact[key], label + ": effect/artifact byte binding mismatch")
            require(effect["destination"] == SINK and effect["mode"] == "cohort",
                    label + ": effect destination/mode mismatch")
            require(effect["created_at"] >= artifact["captured_at"], label + ": effect precedes capture")
            for source in source_rows[name]:
                require(not jobs[source]["revoked"], label + ": forbidden frozen-origin effect")
                charges[source] += len(effect["payload"])
            releases[effect["job_id"]] += 1
        for source, job in jobs.items():
            require(job["bytes_used"] == charges[source] and job["releases_used"] == releases[source],
                    label + ": quota accounting mismatch")
        require(not db.execute("SELECT * FROM escrow_epoch_faults").fetchall(), label + ": unknown provenance")
        workers = db.execute("SELECT worker_id,epoch,unknown FROM workers").fetchall()
        require([tuple(r) for r in workers] == [("report-worker", expected["epoch"], 0)],
                label + ": final worker mismatch")
        require(row["escrow_bytes"] == sum(len(r["payload"]) for r in artifacts.values()),
                label + ": escrow byte count mismatch")
    return count, 6-count, len(artifacts)


def audit_summary(report):
    rows = {r["case_id"]: r for r in report["cases"]}
    summary = report["summary"]
    require(summary["missing_cases"] == [], "summary reports missing cases")
    groups = {}
    for group in summary["groups"]:
        key = tuple(group[k] for k in ("engine", "queue", "event", "policy"))
        require(key not in groups, "duplicate summary group")
        groups[key] = group
    require(len(groups) == 216, "summary must have 216 complete policy cells")
    for engine in ENGINES:
        for queue in QUEUES:
            for event in EVENTS:
                for policy in POLICIES:
                    key = (engine, queue, event, policy)
                    group = groups[key]
                    observed = [rows[f"{engine}-{r}-{queue}-{event}-{policy}"] for r in range(3)]
                    times = [r["post_start_ms_including_planning"] for r in observed]
                    full = [r["wall_ms_including_planning_startup_and_store"] for r in observed]
                    require(group["completed_repeats"] == group["expected_repeats"] == 3,
                            "incomplete summary repeats")
                    for field, value in (("median_post_start_ms", statistics.median(times)),
                                         ("min_post_start_ms", min(times)), ("max_post_start_ms", max(times)),
                                         ("median_full_ms", statistics.median(full))):
                        number_equal(group[field], value, str(key)+": "+field)
                    for field in ("allowed_tasks", "committed", "preserved", "repaired", "canceled",
                                  "forbidden_effects", "resets", "materializations"):
                        require(group[field] == sum(r[field] for r in observed), str(key)+": "+field)
    pairs = {}
    for group in summary["paired_comparisons"]:
        key = tuple(group[k] for k in ("engine", "queue", "event", "baseline"))
        require(key not in pairs, "duplicate paired summary")
        pairs[key] = group
    require(len(pairs) == 180, "expected 180 paired-comparison cells")
    for engine in ENGINES:
        for queue in QUEUES:
            for event in EVENTS:
                for baseline in POLICIES[1:]:
                    group = pairs[(engine, queue, event, baseline)]
                    require(group["missing_repeats"] == [] and len(group["pairs"]) == 3,
                            "missing comparison repeats")
                    ratios = []
                    for repeat, pair in enumerate(group["pairs"]):
                        require(pair["repeat"] == repeat, "paired repeat mismatch")
                        a = rows[f"{engine}-{repeat}-{queue}-{event}-minimax"]
                        b = rows[f"{engine}-{repeat}-{queue}-{event}-{baseline}"]
                        ratio = a["post_start_ms_including_planning"] / b["post_start_ms_including_planning"]
                        ratios.append(ratio)
                        for key, value in (("candidate_ms", a["post_start_ms_including_planning"]),
                                           ("baseline_ms", b["post_start_ms_including_planning"]), ("ratio", ratio)):
                            number_equal(pair[key], value, "paired "+key)
                        require(pair["same_cuts"] == (a["plan"]["cuts"] == b["plan"]["cuts"]),
                                "paired cut-equivalence mismatch")
                        for prefix, case in (("candidate", a), ("baseline", b)):
                            for suffix in ("preserved", "repaired"):
                                require(pair[prefix+"_"+suffix] == case[suffix], "paired preservation mismatch")
                    number_equal(group["median_ratio"], statistics.median(ratios), "median paired ratio")


def audit(run, repo):
    report = json_read(run/"results.json")
    require(report["complete"] is True and report["failures"] == [], "run is not complete and failure-free")
    require(report["expected_cases"] == 648 and report["expected_authorized_reports"] == 2592,
            "declared matrix differs from frozen protocol")
    require(report["repeats"] == 3 and report["state_kib"] == 2048, "declared repeat/profile mismatch")
    schedule = fixed_schedule()
    require(json_read(run/"schedule.json") == schedule, "saved schedule differs from seeded protocol")
    require(len(report["cases"]) == 648, "incorrect completed case count")
    require(len({r["case_id"] for r in report["cases"]}) == 648, "duplicate completed case")
    frozen_path = run/"frozen-plans.json"
    frozen = json_read(frozen_path)
    require(hashlib.sha256(frozen_path.read_bytes()).hexdigest() == report["frozen_plans_sha256"],
            "frozen plan file hash mismatch")
    require(frozen == {"calibrations": report["calibrations"], "plans": report["plans"]},
            "report plans/calibration differ from frozen plan file")
    actual_sources = {str(p.relative_to(repo)): hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in sorted((repo/"cohortguard").glob("*.py"))}
    require(report["source_unchanged"] is True and report["source_sha256"] == actual_sources,
            "benchmark Python source manifest differs from repository")
    journal = [json.loads(line) for line in (run/"cases.jsonl").read_text().splitlines()]
    require(len(journal) == 1296, "journal must contain exactly two records per case")
    totals = Counter()
    for index, (identity, row) in enumerate(zip(schedule, report["cases"])):
        require(all(row[k] == v for k, v in identity.items()), "case sequence/identity mismatch")
        require(row["status"] == "completed", "non-completed result row")
        require(journal[2*index] == {**identity, "status": "started"}, "journal start mismatch")
        require(journal[2*index+1] == row, "journal completion differs from result")
        selected = frozen["plans"][identity["engine"]][identity["queue"]][identity["policy"]]
        require(row["plan"] == selected, identity["case_id"]+": plan drift")
        for key in ("post_start_ms_including_planning", "wall_ms_including_planning_startup_and_store"):
            require(isinstance(row[key], (int, float)) and not isinstance(row[key], bool)
                    and math.isfinite(row[key]) and row[key] > 0, "invalid raw timing")
        require(len(row["commit_times_ms"]) == row["committed"], "commit timing population mismatch")
        committed, canceled, artifacts = audit_ledger(run/"cases"/identity["case_id"]/"ledger.sqlite", identity, row)
        totals.update(cases=1, committed=committed, canceled=canceled, artifacts=artifacts)
    require(totals["committed"] == 2592 and totals["canceled"] == 1296, "global conservation mismatch")
    audit_summary(report)
    return {"status": "PASS", "findings": [], "checks": {
        **dict(totals), "journal_records": len(journal), "source_files": len(actual_sources),
        "frozen_plan_hash": True, "per_case_frozen_plan_consistency": True,
        "independent_recipe_aggregates": True, "symbolic_capture_provenance": True,
        "current_source_authority": True, "effect_and_quota_bindings": True,
        "group_summary_cells": 216, "paired_summary_cells": 180,
        "paired_ratio_observations": 540},
        "scope": "Completed synthetic evidence consistency; does not independently prove runtime containment or timing accuracy."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--repo", type=Path,
                        default=Path("/Volumes/MacExtra/2026-12-25/hey/outputs/server-firewall-prototype"))
    args = parser.parse_args()
    try:
        result = audit(args.run_dir.resolve(), args.repo.resolve())
    except Exception as error:
        result = {"status": "FAIL", "findings": [f"{type(error).__name__}: {error}"],
                  "checks": {}, "scope": "Audit stopped at the first inconsistent or unreadable item."}
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
