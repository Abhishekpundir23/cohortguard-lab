"""Check all 6! logical orders of a fixed two-source history on fresh SQLite files."""

import argparse
from collections import Counter
from contextlib import closing
from itertools import permutations
import json
from pathlib import Path
import sqlite3
import tempfile

from cohortguard.temporal import TemporalController
from cohortguard.temporal_audit import audit


OPERATIONS = ("read_B", "capture_A", "attempt_1", "attempt_2", "revoke_B", "fault")
PAYLOAD = b"synthetic report"


def predict(order):
    """Derive the verdict solely from positions, before instantiating the controller."""
    read, capture, one, two, revoke, fault = map(order.index, OPERATIONS)
    read_ok = read < revoke
    captured = capture < fault
    mixed = read_ok and read < capture and captured
    eligible = [i for i in (one, two) if capture < i < fault and (not mixed or i < revoke)]
    first = min(eligible, default=None)
    # Two registrations, one epoch start and the initial A read precede the permutation.
    positions = [revoke, fault]
    if read_ok:
        positions.append(read)
    if captured:
        positions.append(capture)
    if first is not None:
        positions.append(first)
    positions.sort()
    return {
        "read_allowed": read_ok, "captured": captured, "mixed": mixed,
        "first_commit": order[first] if first is not None else None,
        "retry": order[max(one, two)] if first is not None and first < max(one, two) else None,
        "sequence": 5 + positions.index(first) if first is not None else None,
        "fault_sequence": 5 + positions.index(fault), "events": 4 + len(positions),
        "disputed": first is not None,
    }


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def exercise(path, row):
    expected = row["expected"]
    controller = TemporalController(path, clock=lambda: 10)
    for job in ("A", "B"):
        controller.register_job(job, "tenant", "sink")
    epoch = controller.start_worker("worker")
    check(controller.observe_read("worker", epoch, "A")["allowed"], "initial read")
    actions = {
        "read_B": lambda: controller.observe_read("worker", epoch, "B"),
        "capture_A": lambda: controller.capture_artifact("worker", epoch, "A", PAYLOAD, "copy"),
        "revoke_B": lambda: controller.revoke_job("B"),
        "fault": lambda: controller.mark_unknown("worker", epoch),
    }
    reasons = row["reasons"] = {}
    sequences = row["sequences"] = {}
    for op in row["order"]:
        if op == "fault":
            before = audit(path)
            row["pre_fault_effects"] = before["effects"]
        if op in actions:
            result = actions[op]()
            allowed = {"read_B": expected["read_allowed"], "capture_A": expected["captured"]}.get(op, True)
        else:
            result = controller.commit_artifact("copy", "sink", "report")
            allowed = op in (expected["first_commit"], expected["retry"])
            sequences[op] = result.get("sequence")
            check(sequences[op] == (expected["sequence"] if allowed else None), op + " sequence")
            check(result["replayed"] == (op == expected["retry"]), op + " retry")
        reasons[op] = result["reason"]
        check(result["allowed"] == allowed, op + " decision")

    after = audit(path)
    row["effects"] = after["effects"]
    row["disputed"] = after["status"] == "disputed"
    committed = expected["first_commit"] is not None
    effect = {"effect_id": "report", "artifact_id": "copy", "sequence": expected["sequence"]}
    clean = {**effect, "status": "authorized", "fault_sequence": None}
    disputed = {**effect, "status": "disputed", "fault_sequence": expected["fault_sequence"]}
    check(before["status"] == "ok" and before["effects"] == ([clean] if committed else []),
          "pre-fault authorization")
    check(before["events"] + 1 == expected["fault_sequence"], "fault position")
    check(after["events"] == expected["events"] and row["disputed"] == expected["disputed"],
          "final audit status or event count")
    check(after["effects"] == ([disputed] if committed else []), "final effect disposition")
    with closing(sqlite3.connect(path)) as db:
        effects = db.execute("SELECT effect_id, job_id, destination, payload FROM effects").fetchall()
        origins = db.execute("SELECT source_job_id FROM escrow_sources ORDER BY source_job_id").fetchall()
        charges = db.execute("SELECT job_id,bytes_used,releases_used FROM jobs ORDER BY job_id").fetchall()
    check(effects == ([("report", "A", "sink", PAYLOAD)] if committed else []), "stored effect")
    check(origins == [("A",)] * expected["captured"] + [("B",)] * expected["mixed"], "origins")
    size = len(PAYLOAD) if committed else 0
    check(charges == [("A", size, int(committed)), ("B", size if expected["mixed"] else 0, 0)],
          "quota accounting")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=False)
    counts = Counter()
    failures = []
    with (output / "orders.jsonl").open("x") as stream:
        for order in permutations(OPERATIONS):
            row = {"order": order, "expected": predict(order)}
            try:
                with tempfile.TemporaryDirectory() as directory:
                    exercise(Path(directory) / "ledger.sqlite", row)
            except Exception as error:
                row["error"] = repr(error)
                failures.append({"order": order, "error": row["error"]})
            else:
                counts.update(passed=1, committed=len(row["effects"]),
                              disputed=int(row["disputed"]), retries=sum(
                                  reason == "already_committed" for reason in row["reasons"].values()))
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")
            stream.flush()
    summary = {
        "scope": "Six labeled operations, one epoch, constant clock, sequential logical orders.",
        "orders": counts["passed"] + len(failures), **counts, "failures": failures,
        "complete": counts["passed"] == 720 and not failures,
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({**summary, "failures": len(failures)}))
    return 0 if summary["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
