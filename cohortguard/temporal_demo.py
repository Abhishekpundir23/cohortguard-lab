"""Deterministic report releases interleaved with logical permission changes."""

import argparse
from contextlib import closing
from dataclasses import asdict
import json
import os
from pathlib import Path
import sqlite3
import time

from .process_runner import ProcessRunner
from .recovery import Task
from .recovery_bench import source_hashes
from .report_fixture import compute_report, make_fixture
from .temporal import TemporalController
from .temporal_audit import audit


SINK = "report-store"
STATE_KIB = 2048
# The coordinator fixes a generation and a report recipe before execution.
TASKS = {t.task_id: t for t in (
    Task("early", "A1", 1), Task("pending", "A1", 1),
    Task("independent", "B", 1), Task("replacement", "A2", 1),
    Task("mixed", "B", 2), Task("uncertain", "C", 1),
    Task("held", "C", 1), Task("expiring", "D", 1),
)}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run_trace(directory, engine):
    directory.mkdir()
    path = directory / "ledger.sqlite"
    now = 10
    controller = TemporalController(path, clock=lambda: now)
    for grant in ("A1", "B", "C", "D"):
        controller.register_job(grant, "tenant", SINK, expires_at=11 if grant == "D" else None)
    epoch = controller.start_worker("reports")
    attempts, originals = [], {}
    origin = time.monotonic_ns()

    def journal(row):
        # A start without a return is an unknown outcome until ledger replay.
        with (directory / "attempts.jsonl").open("a") as stream:
            stream.write(json.dumps(row) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def capture(task_id, *, repair=False, revoke_before_capture=False):
        task = TASKS[task_id]
        require(controller.observe_read("reports", epoch, task.source)["allowed"], "read denied")
        response = runner.task(task)
        expected = compute_report(make_fixture(task.source, STATE_KIB), task.work)
        require(response["payload"] == {
            "task_id": task_id, "source": task.source, "marker": "SYNTHETIC_" + task.source,
            "value": expected,
        }, "incorrect synthetic report")
        if revoke_before_capture:
            require(controller.revoke_job(task.source)["allowed"], "revocation failed")
        payload = json.dumps(response["payload"], sort_keys=True).encode()
        artifact = ("repair-" if repair else "initial-") + task_id
        result = controller.capture_artifact("reports", epoch, task.source, payload, artifact)
        require(result["reason"] == "captured", "capture failed")

    def commit(task_id, reason="committed", *, repair=False):
        artifact = ("repair-" if repair else "initial-") + task_id
        observation = {"attempt": len(attempts) + 1, "artifact_id": artifact,
                       "effect_id": task_id, "logical_time": now}
        journal({**observation, "phase": "started"})
        before = time.monotonic_ns() - origin
        decision = controller.commit_artifact(artifact, SINK, task_id)
        returned = time.monotonic_ns() - origin
        observation.update(before_ns=before, returned_ns=returned, **decision)
        journal({**observation, "phase": "returned"})
        attempts.append(observation)
        require(decision["reason"] == reason, f"{task_id}: {decision}")
        require(decision["allowed"] == (reason in ("committed", "already_committed")),
                "inconsistent release decision")
        if reason == "committed":
            require(task_id not in originals and not decision["replayed"], "duplicate release")
            originals[task_id] = {"sequence": decision["sequence"], "ack_ns": returned}
        elif reason == "already_committed":
            require(decision["replayed"] and decision["sequence"] == originals[task_id]["sequence"],
                    "retry did not refer to the original decision")

    def reset():
        nonlocal epoch
        require(controller.retire_worker("reports", epoch)["allowed"], "retirement failed")
        runner.reset()
        epoch = controller.start_worker("reports")

    with ProcessRunner(engine, directory / "process", state_kib=STATE_KIB) as runner:
        capture("early")
        commit("early")
        capture("pending")
        require(controller.revoke_job("A1")["allowed"], "revocation failed")
        controller.register_job("A2", "tenant", SINK)
        commit("early", "already_committed")
        commit("pending", "source_revoked")

        # The first B artifact predates A2 exposure. The second needs repair.
        reset()
        capture("independent")
        capture("replacement", revoke_before_capture=True)
        commit("replacement", "source_revoked")
        capture("mixed")
        commit("independent")
        commit("mixed", "source_revoked")
        reset()
        capture("mixed", repair=True)
        commit("mixed", repair=True)

        reset()
        old_epoch = epoch
        capture("uncertain")
        commit("uncertain")
        capture("held")
        reset()
        require(controller.mark_unknown("reports", old_epoch)["allowed"], "fault report failed")
        commit("uncertain", "already_committed")
        commit("held", "unknown_exposure")
        capture("held", repair=True)
        commit("held", repair=True)

        capture("expiring")
        now = 11
        commit("expiring", "source_expired")

    result = audit(path)
    statuses = {row["effect_id"]: row["status"] for row in result["effects"]}
    require(statuses == {"early": "authorized", "independent": "authorized", "mixed": "authorized",
                         "uncertain": "disputed", "held": "authorized"}, "unexpected historical audit")
    for row in result["effects"]:
        require(originals[row["effect_id"]]["sequence"] == row["sequence"], "sequence mismatch")
    with closing(sqlite3.connect(path)) as db:
        # Demonstrate exactly where the previous batch-only check is misleading.
        flagged = [row[0] for row in db.execute(
            """SELECT DISTINCT e.effect_id FROM escrow_effects e
               JOIN escrow_sources s USING(artifact_id) JOIN jobs j ON j.job_id=s.source_job_id
               WHERE j.revoked=1 ORDER BY e.effect_id"""
        )]
        history = [{"sequence": seq, "kind": kind, "data": json.loads(data)}
                   for seq, kind, data in db.execute(
                       "SELECT sequence,kind,data FROM authority_events ORDER BY sequence")]
    require(flagged == ["early"], "unexpected final-state comparison")
    return {"engine": engine, "attempts": attempts, "original_commits": originals,
            "audit": result, "flagged_by_final_revocation_only": flagged, "history": history}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args(argv).output
    output.mkdir(parents=True, exist_ok=False)
    report = {"source_sha256": source_hashes(), "state_kib": STATE_KIB,
              "recipes": [asdict(task) for task in TASKS.values()],
              "timing": "Logical policy clock. Attempt and acknowledgment times are monotonic ns "
                        "from each trace start. No deadline or performance comparison.",
              "traces": [], "complete": False}
    try:
        for engine in ("exec", "fork"):
            report["traces"].append(run_trace(output / engine, engine))
        require(source_hashes() == report["source_sha256"], "source changed during run")
        report["complete"] = True
    except Exception as error:
        report["failure"] = repr(error)
        raise
    finally:
        (output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Both Linux traces matched expected historical decisions, including one dispute each.")


if __name__ == "__main__":
    main()
