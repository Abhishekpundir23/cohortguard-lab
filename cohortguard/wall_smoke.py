"""Instrument one forced repair in a fresh Linux container. No policy ranking."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time

from .clock_probe import probes
from .deadline import Offer, check
from .process_runner import ProcessRunner
from .recovery_bench import source_hashes
from .report_fixture import compute_report, make_fixture
from .resources import snapshot, summarize
from .temporal import TemporalController
from .temporal_audit import audit_snapshot
from .wall_clock import (Change, Inbox, MS, Plan, STATE_KIB, bind_changes, matrix,
                         publish_changes, publish_offers, stored_outcome)


LIMITS = {"cpu.max": "100000 100000", "memory.max": 256 * 1024**2, "pids.max": 64}
SINK = "report-store"
# An instrumentation control. Hold the mixed copy until the change returns.
CONTROL = Plan((
    Offer("first", "A", 1, 0, 900 * MS),
    Offer("mixed", "B", 1, 10 * MS, 1800 * MS),
    Offer("last", "C", 1, 100 * MS, 2100 * MS),
), (Change("A", 1000 * MS),))


def _service(directory, raw):
    setup = time.monotonic_ns()
    origin = setup

    def now():
        return time.monotonic_ns() - origin

    controller = TemporalController(directory / "ledger.sqlite", clock=now)
    for source in ("A", "B", "C"):
        controller.register_job(source, "tenant", SINK)
    origin = time.monotonic_ns()
    inbox = Inbox(now)
    raw.update(setup_ns=origin - setup, arrivals=inbox.arrivals, changes=inbox.changes,
               attempts=[], admissions=[], operations=[])

    def measured(operation, fn, *args):
        start = now()
        result = fn(*args)
        raw["operations"].append({"operation": operation, "begin_ns": start, "end_ns": now()})
        return result

    def dispatch(index):
        # This forced control has a single fixed task order.
        while len((view := inbox.view()).arrived) <= index:
            if arrivals.done():
                arrivals.result()
                view = inbox.view()
                check(len(view.arrived) > index, "missing arrival")
                break
            time.sleep(0.001)
        task = view.arrived[index]
        raw["admissions"].append({"task_id": task.task_id, "admitted": True,
                                  "observed_ns": view.now_ns, "revoked": sorted(view.revoked)})
        return task

    def capture(task, artifact):
        read = measured("read-" + artifact, controller.observe_read, "reports", epoch, task.source)
        check(read["allowed"], "read unavailable during forced control")
        response = measured("scan-" + artifact, runner.task, task)
        payload = json.dumps(response["payload"], sort_keys=True).encode()
        result = measured("capture-" + artifact, controller.capture_artifact,
                          "reports", epoch, task.source, payload, artifact)
        check(result["reason"] == "captured", "capture failed")
        raw["operations"][-1]["retained_payload_bytes"] = response["retained_payload_bytes"]

    def release(task, artifact):
        row = {"task_id": task.task_id, "artifact_id": artifact}
        raw["attempts"].append(row)
        row["invoked_ns"] = now()
        decision = controller.commit_artifact(artifact, SINK, task.task_id)
        row.update(returned_ns=now(), decision=decision)

    with ThreadPoolExecutor(max_workers=2) as producers:
        arrivals = producers.submit(publish_offers, CONTROL, inbox)
        changes = producers.submit(publish_changes, CONTROL, inbox, controller.revoke_job)
        raw["worker_start_ns"] = now()
        with ProcessRunner("fork", directory / "process", state_kib=STATE_KIB) as runner:
            raw["worker_ready_ns"] = now()
            epoch = measured("begin-epoch", controller.start_worker, "reports")
            first = dispatch(0)
            capture(first, "a")
            release(first, "a")
            mixed = dispatch(1)
            capture(mixed, "ab")
            measured("forced-hold", changes.result)
            release(mixed, "ab")
            check(raw["attempts"][-1]["decision"]["reason"] == "source_revoked",
                  "expected collateral refusal")
            retired = measured("retire", controller.retire_worker, "reports", epoch)
            check(retired["allowed"], "retirement failed")
            measured("reset", runner.reset)
            epoch = measured("begin-repair", controller.start_worker, "reports")
            capture(mixed, "b")
            release(mixed, "b")
            last = dispatch(2)
            capture(last, "bc")
            release(last, "bc")
            arrivals.result()
            raw["shutdown_begin_ns"] = now()
    raw["shutdown_end_ns"] = now()


def _check_store(db, raw):
    audit = audit_snapshot(db)
    check(audit["status"] == "ok" and len(audit["effects"]) == 3, "unexpected effect set")
    terms = set(db.execute("SELECT job_id,tenant,destination,byte_budget,max_releases,expires_at FROM jobs"))
    check(terms == {(s, "tenant", SINK, 100000, 10, None) for s in ("A", "B", "C")},
          "unexpected authority terms")
    revokes = [(seq, json.loads(data)["job_id"]) for seq, data in db.execute(
        "SELECT sequence,data FROM authority_events WHERE kind='revoke' ORDER BY sequence")]
    changes = bind_changes(CONTROL, raw["changes"], revokes)
    effects = {e["effect_id"]: e for e in audit["effects"]}
    ops = {row["operation"]: row for row in raw["operations"]}
    reads = [json.loads(data) for data, in db.execute(
        "SELECT data FROM authority_events WHERE kind='read' ORDER BY sequence")]
    check(len(reads) == 4, "wrong read count")
    attempts = raw["attempts"]
    check([row["artifact_id"] for row in attempts] == ["a", "ab", "b", "bc"], "wrong attempts")
    first, mixed, last = raw["admissions"]
    check(ops["begin-epoch"]["end_ns"] <= first["observed_ns"]
          and attempts[0]["returned_ns"] <= mixed["observed_ns"]
          and changes["A"]["published_ns"] <= ops["forced-hold"]["end_ns"]
          <= attempts[1]["invoked_ns"] <= attempts[1]["returned_ns"] <= ops["retire"]["begin_ns"]
          and attempts[2]["returned_ns"] <= last["observed_ns"], "overlapping serial operations")
    records = []
    for row, event, index, expected_origins in zip(
            attempts, reads, (0, 1, 1, 2), ({"A"}, {"A", "B"}, {"B"}, {"B", "C"})):
        offer = CONTROL.offers[index]
        artifact = row["artifact_id"]
        task = offer.task_id
        check(row["task_id"] == task, "wrong effect ID")
        origins = {x[0] for x in db.execute(
            "SELECT source_job_id FROM escrow_sources WHERE artifact_id=?", (artifact,))}
        check(origins == expected_origins, "wrong captured origins")
        source, payload, captured = db.execute(
            "SELECT job_id,payload,captured_at FROM escrow_artifacts WHERE artifact_id=?",
            (artifact,)).fetchone()
        expected = {"source": offer.source, "task_id": task, "marker": "SYNTHETIC_" + offer.source,
                    "value": compute_report(make_fixture(offer.source, STATE_KIB), offer.work)}
        check(source == offer.source and json.loads(payload) == expected, "wrong report bytes")
        start, end = row["invoked_ns"], row["returned_ns"]
        read = ops["read-" + artifact]
        capture = ops["capture-" + artifact]
        check(event["job_id"] == offer.source
              and raw["admissions"][index]["observed_ns"] <= read["begin_ns"]
              <= event["checked_at"] <= read["end_ns"], "wrong read interval")
        check(capture["begin_ns"] <= captured <= capture["end_ns"]
              <= start <= end <= raw["shutdown_begin_ns"], "wrong release interval")
        check(capture["retained_payload_bytes"] == len(origins) * STATE_KIB * 1024,
              "unexpected retained state")
        if artifact == "ab":
            check(changes["A"]["returned_ns"] <= start and row["decision"] == {
                "allowed": False, "effect_id": task, "reason": "source_revoked", "replayed": False},
                "missing collateral refusal")
            continue
        effect = effects[task]
        check(row["decision"] == {"allowed": True, "reason": "committed", "effect_id": task,
                                  "replayed": False, "sequence": effect["sequence"]}
              and effect["artifact_id"] == artifact, "effect binding mismatch")
        checked, sink = db.execute("SELECT created_at,destination FROM effects WHERE effect_id=?",
                                   (task,)).fetchone()
        check(start <= checked <= end and sink == SINK, "invalid check time or destination")
        score = stored_outcome(offer, effect, origins, changes, start, end)
        records.append(dict(task_id=task, sequence=effect["sequence"], checked_ns=int(checked),
                            origins=sorted(origins), **score))
    return {"audit": audit, "changes": changes, "reports": records}


def reconcile(directory, raw):
    check(raw["plan"] == CONTROL.manifest(), "changed control")
    check(raw["setup_ns"] >= 0 and 0 <= raw["worker_start_ns"] <= raw["worker_ready_ns"]
          <= raw["shutdown_begin_ns"] <= raw["shutdown_end_ns"], "bad service interval")
    steps = ["begin-epoch", "read-a", "scan-a", "capture-a", "read-ab", "scan-ab",
             "capture-ab", "forced-hold", "retire", "reset", "begin-repair", "read-b",
             "scan-b", "capture-b", "read-bc", "scan-bc", "capture-bc"]
    check([row["operation"] for row in raw["operations"]] == steps, "missing operations")
    previous = raw["worker_ready_ns"]
    for row in raw["operations"]:
        check(previous <= row["begin_ns"] <= row["end_ns"] <= raw["shutdown_begin_ns"],
              "operation clock regression")
        previous = row["end_ns"]
    check(len(raw["admissions"]) == len(raw["arrivals"]) == len(CONTROL.offers), "missing offers")
    previous = 0
    for offer, arrival, decision in zip(CONTROL.offers, raw["arrivals"], raw["admissions"]):
        check(offer.task_id == arrival["task_id"] == decision["task_id"] and decision["admitted"]
              and previous <= arrival["dispatched_ns"] and decision["revoked"] in ([], ["A"])
              and offer.arrival == arrival["scheduled_ns"] <= arrival["dispatched_ns"]
              <= decision["observed_ns"] <= raw["shutdown_begin_ns"], "incorrect dispatch")
        previous = arrival["dispatched_ns"]
        for change in raw["changes"]:
            observed = decision["observed_ns"]
            # A tie alone cannot establish publication order.
            if change["published_ns"] != observed:
                check((change["source"] in decision["revoked"]) == (change["published_ns"] < observed),
                      "incorrect permission visibility")
    resources = summarize(raw["before"], raw["after"])
    check(resources["limits"] == LIMITS and resources["cpu_delta_usec"] > 0,
          "wrong limits or no recorded CPU")
    check(not any(raw["after"]["memory.events"].get(key, 0)
                  for key in ("oom", "oom_kill", "oom_group_kill")), "out of memory")
    uri = (directory / "ledger.sqlite").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
        db.execute("BEGIN")
        return dict(_check_store(db, raw), resources=resources)


def _save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def run(directory):
    directory.mkdir(parents=True, exist_ok=False)
    raw = {"plan": CONTROL.manifest(), "source_sha256": source_hashes(), "complete": False}
    try:
        raw["before"] = snapshot()
        check(all(raw["before"][name] == value for name, value in LIMITS.items()), "wrong limits")
        try:
            _service(directory, raw)
        finally:
            raw["after"] = snapshot()
        result = reconcile(directory, raw)
        _save(directory / "results.json", result)
        _save(directory / "probes.json", probes())
        _save(directory / "matrix.json", list(matrix()))
        check(raw["source_sha256"] == source_hashes(), "source changed during control")
        raw["complete"] = True
        return result
    except Exception as error:
        raw["failure"] = repr(error)
        raise
    finally:
        _save(directory / "observations.json", raw)


def verify(directory):
    def read(filename):
        return json.loads((directory / filename).read_text())

    raw = read("observations.json")
    current = source_hashes()
    check(raw["complete"] and raw["source_sha256"]
          and all(current.get(f) == digest for f, digest in raw["source_sha256"].items()),
          "incomplete control or changed source")
    result = reconcile(directory, raw)
    check(result == read("results.json"), "replay mismatch")
    check(probes() == read("probes.json") and list(matrix()) == read("matrix.json"),
          "changed probes or plan")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args(argv)
    result = run(args.output) if args.output else verify(args.verify)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
