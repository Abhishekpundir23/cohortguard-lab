"""Replay a fixed logical schedule over real synthetic Linux report workers."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time

from .deadline import Offer, check, reconcile
from .process_runner import ProcessRunner
from .recovery_bench import source_hashes
from .temporal import TemporalController
from .temporal_demo import SINK


STATE_KIB = 4096
OFFERS = (
    Offer("preserved", "B1", 1, 1, 10),
    Offer("before", "A1", 1, 1, 10),
    Offer("collateral", "B1", 1, 1, 10),
    Offer("repaired", "B1", 1, 1, 10),
    Offer("rejected", "B1", 2, 1, 10),
    Offer("tie", "A2", 1, 6, 10),
    Offer("after", "A3", 1, 7, 10),
    Offer("late", "H1", 1, 12, 16),
    Offer("lost", "D1", 1, 12, 16),
    Offer("disputed", "J1", 1, 12, 16),
    Offer("overdue", "F1", 1, 12, 15),
    Offer("exact", "F1", 1, 12, 16),
)
CATALOG = {offer.task_id: offer for offer in OFFERS}


def immediate(tick, target):
    return (tick, "call", target), (tick, "reply", target)


# At a given tick, policy changes precede new work. A reply at the deadline
# counts. The schedule can withhold a reply while unrelated requests proceed.
SCHEDULE = (
    (0, "setup", None),
    (1, "admit", "preserved"), (1, "admit", "before"), (1, "admit", "collateral"),
    (1, "admit", "repaired"), (1, "reject", "rejected"),
    (2, "capture", "preserved"), (3, "capture", "before"),
    (4, "capture", "collateral"), (5, "capture", "repaired"),
    (6, "admit", "tie"), (6, "reset", None), (6, "capture", "tie"),
    (7, "admit", "after"), (7, "reset", None), (8, "capture", "after"),
    (9, "revoke", "A1"),
    *immediate(9, "before"), *immediate(9, "collateral"), *immediate(9, "repaired"),
    (9, "call", "preserved"), (9, "reset", None), (9, "repair", "repaired"),
    (10, "revoke", "A2"), *immediate(10, "tie"),
    (10, "reply", "preserved"), *immediate(10, "repaired"),
    (11, "revoke", "A3"), *immediate(11, "after"),
    (12, "admit", "late"), (12, "admit", "lost"),
    (12, "admit", "disputed"), (12, "admit", "overdue"), (12, "admit", "exact"),
    (12, "reset", None), (12, "capture", "late"), (13, "call", "late"),
    (13, "reset", None), (13, "capture", "lost"),
    (13, "call", "lost"), (13, "drop", "lost"),
    (14, "revoke", "H1"), (14, "revoke", "D1"), *immediate(14, "lost"),
    (14, "reset", None), (14, "capture", "disputed"), *immediate(14, "disputed"),
    (15, "fault", None), (15, "reset", None), (15, "capture", "overdue"), (15, "capture", "exact"),
    (16, "call", "overdue"), (16, "drop", "overdue"),
    *immediate(16, "exact"), (17, "reply", "late"),
    (18, "revoke", "F1"), *immediate(19, "overdue"), *immediate(19, "exact"),
)


def _execute(directory, runner, steps):
    path = directory / "ledger.sqlite"
    tick = 0
    controller = TemporalController(path, clock=lambda: tick)
    artifacts, pending = {}, {}
    origin = time.monotonic_ns()
    with closing(sqlite3.connect(path)) as observer:
        for tick, op, target in SCHEDULE:
            step = {"tick": tick, "op": op, "target": target,
                    "begin_ns": time.monotonic_ns() - origin}
            if op == "setup":
                for generation in sorted({offer.source for offer in OFFERS}):
                    controller.register_job(generation, "tenant", SINK)
                epoch = controller.start_worker("reports")
            elif op in ("admit", "reject"):
                # Fixed at arrival. No scheduler sees future changes.
                check(CATALOG[target].arrival == tick, "incorrect arrival")
            elif op == "reset":
                check(controller.retire_worker("reports", epoch)["allowed"], "retirement failed")
                runner.reset()
                epoch = controller.start_worker("reports")
            elif op == "revoke":
                check(controller.revoke_job(target)["allowed"], "revocation failed")
            elif op == "fault":
                check(controller.mark_unknown("reports", epoch)["allowed"], "fault not recorded")
            elif op in ("capture", "repair"):
                task = CATALOG[target]
                check(controller.observe_read("reports", epoch, task.source)["allowed"], "read denied")
                value = runner.task(task)
                payload = json.dumps(value["payload"], sort_keys=True).encode()
                artifact = f"{op}-{target}"
                result = controller.capture_artifact("reports", epoch, task.source, payload, artifact)
                check(result["reason"] == "captured", "capture failed")
                artifacts[target] = artifact
                step["retained_payload_bytes"] = value["retained_payload_bytes"]
            elif op == "call":
                # The real local call runs now. The logical transport below can
                # deliver the result later or drop it before the broker sees it.
                step.update(artifact_id=artifacts[target], destination=SINK)
                pending[target] = controller.commit_artifact(
                    step["artifact_id"], step["destination"], target)
            elif op == "reply":
                step["decision"] = pending.pop(target)
            elif op == "drop":
                del pending[target]
            else:
                raise ValueError(f"unknown operation {op}")
            step["end_ns"] = time.monotonic_ns() - origin
            step["sequence_after"], = observer.execute(
                "SELECT last_sequence FROM history_metadata").fetchone()
            steps.append(step)


def verify(directory, state_kib=STATE_KIB):
    """Recompute the score from a closed ledger and the broker's observations."""
    trace = json.loads((directory / "trace.json").read_text())
    result = reconcile(directory / "ledger.sqlite", OFFERS, SCHEDULE, trace, state_kib)
    observed = {row["task_id"]: row["outcome"] for row in result["offers"]}
    check(observed == {
        "preserved": "on_time", "before": "canceled", "collateral": "missed",
        "repaired": "on_time", "rejected": "missed", "tie": "canceled", "after": "missed",
        "late": "late", "lost": "unknown", "disputed": "on_time", "exact": "on_time",
        "overdue": "missed",
    }, "unexpected deadline outcome")
    check([e["effect_id"] for e in result["audit"]["effects"] if e["status"] == "disputed"]
          == ["disputed"], "unexpected dispute")
    return result


def run_trace(directory, engine, state_kib=STATE_KIB):
    directory.mkdir()
    trace = {"engine": engine, "offers": [offer.recipe(state_kib) for offer in OFFERS],
             "steps": []}
    try:
        with ProcessRunner(engine, directory / "process", state_kib=state_kib) as runner:
            _execute(directory, runner, trace["steps"])
    finally:
        (directory / "trace.json").write_text(json.dumps(trace, indent=2) + "\n")
    return verify(directory, state_kib)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="fresh directory for both engines")
    mode.add_argument("--verify", type=Path, help="replay one engine's trace and ledger")
    args = parser.parse_args(argv)
    if args.verify:
        print(json.dumps(verify(args.verify), indent=2))
        return
    args.output.mkdir(parents=True, exist_ok=False)
    report = {"source_sha256": source_hashes(), "state_kib": STATE_KIB, "complete": False,
              "clock": "Logical ticks for policy, arrivals and reply delivery. Measured step "
                       "boundaries are monotonic ns from setup, excluded from all deadline scores.",
              "engines": {}}
    try:
        for engine in ("exec", "fork"):
            report["engines"][engine] = run_trace(args.output / engine, engine)
        check(report["engines"]["exec"] == report["engines"]["fork"], "engine scores differ")
        check(source_hashes() == report["source_sha256"], "changed source")
        report["complete"] = True
    except Exception as error:
        report["failure"] = repr(error)
        raise
    finally:
        (args.output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["engines"]["exec"]["summary"], indent=2))


if __name__ == "__main__":
    main()
