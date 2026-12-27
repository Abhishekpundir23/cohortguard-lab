"""One protected report workload per fresh bounded Linux container."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
from dataclasses import asdict
import json
import os
from pathlib import Path
import threading
import time

from .baseline_cases import resolve
from .baseline_policy import Slot, choose
from .deadline import check
from .process_runner import ProcessRunner
from .recovery_bench import source_hashes
from .resources import snapshot
from .temporal import TemporalController
from .temporal_audit import AuditError
from .wall_clock import Inbox, STATE_KIB, publish_changes, publish_offers
from .wall_smoke import LIMITS, SINK


class ObservedController(TemporalController):
    """Observe the same write transaction that made a decision, including a denial.

    The parent still owns all authority decisions and commits. Each caller sees
    only its own transaction end, even if another writer finishes before return.
    """

    def __init__(self, *args, **kwargs):
        self.observed = threading.local()
        super().__init__(*args, **kwargs)

    @contextmanager
    def _transaction(self):
        with super()._transaction() as db:
            yield db
            prefix, = db.execute("SELECT last_sequence FROM history_metadata").fetchone()
            revoked = [s for s, in db.execute("SELECT job_id FROM jobs WHERE revoked=1 ORDER BY job_id")]
        self.observed.prefix = prefix
        self.observed.revoked = revoked


def _write(path, value):
    temp = path.with_suffix(".tmp")
    with temp.open("w") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


class Dispatcher:
    """Serial report execution. The chosen policy receives no plan or broker."""

    def __init__(self, directory, controller, engine, policy, now, journal, runner_factory=ProcessRunner):
        self.directory, self.controller = directory, controller
        self.engine, self.policy, self.now = engine, policy, now
        self.journal, self.runner_factory = journal, runner_factory
        self.workers = [None, None]
        self.slots = [None, None]
        self.epochs = [0, 0]
        self.done = set()
        self.stack = ExitStack()

    def _measure(self, steps, op, fn, *args, transactional=False, **kwargs):
        step = {"op": op, "begin_ns": self.now()}
        steps.append(step)
        result = fn(*args, **kwargs)
        step["end_ns"] = self.now()
        if transactional:
            step.update(prefix=self.controller.observed.prefix,
                        revoked=self.controller.observed.revoked, result=result)
        return result

    def _attempt(self, row, task, action):
        index = row["slot"]
        worker_id = f"slot-{index}"
        artifact = f"{task.task_id}-{len(row['attempts'])}"
        steps = []
        row["attempts"].append({"artifact_id": artifact, "action": action, "steps": steps})

        def transaction(name, method, *args):
            return self._measure(steps, name, method, *args, transactional=True)

        if action == "start":
            worker = self._measure(steps, "create", self.runner_factory, self.engine,
                                   self.directory / worker_id, state_kib=STATE_KIB)
            self.workers[index] = self.stack.enter_context(worker)
        elif action == "reset":
            retired = transaction("retire", self.controller.retire_worker, worker_id, self.epochs[index])
            check(retired["allowed"], "retirement failed")
            self._measure(steps, "reset", self.workers[index].reset)
        if action != "reuse":
            self.epochs[index] = transaction("start", self.controller.start_worker, worker_id)
            self.slots[index] = Slot(frozenset(), 0)
        epoch = self.epochs[index]
        read = transaction("read", self.controller.observe_read, worker_id, epoch, task.source)
        origins = self.slots[index].origins
        if read["allowed"]:
            origins = origins | {task.source}
        self.slots[index] = Slot(origins, len(self.done) + 1)
        if not read["allowed"]:
            check(read["reason"] == "job_revoked", "unexpected read refusal")
            return "read_revoked"

        response = self._measure(steps, "scan", self.workers[index].task, task)
        for key in ("retained", "source_materialized", "retained_payload_bytes",
                    "materialization_cpu_ms", "materialization_wall_ms", "cpu_ms"):
            steps[-1][key] = response[key]
        payload = json.dumps(response["payload"], sort_keys=True).encode()
        capture = transaction("capture", self.controller.capture_artifact,
                              worker_id, epoch, task.source, payload, artifact)
        check(capture["reason"] == "captured", "expected a fresh capture")
        decision = transaction("commit", self.controller.commit_artifact, artifact, SINK, task.task_id)
        if decision["allowed"]:
            check(decision["reason"] == "committed", "unexpected replay")
            return "stored"
        check(decision["reason"] == "source_revoked", "unexpected release refusal")
        return "required_revoked" if task.source in steps[-1]["revoked"] else "collateral"

    def dispatch(self, view, decisions):
        choice = choose(self.policy, view, frozenset(self.done), tuple(self.slots))
        selected = self.now()
        check(choice is not None, "ready work left unselected")
        task = next(o for o in view.arrived if o.task_id == choice.task_id)
        row = dict(asdict(choice), view_ns=view.now_ns, selected_ns=selected,
                   visible=len(view.arrived), revoked=sorted(view.revoked), attempts=[])
        decisions.append(row)
        if choice.action == "withdrawn":
            result = "withdrawn"
        else:
            result = self._attempt(row, task, choice.action)
            if result == "collateral":
                result = self._attempt(row, task, "reset")
                check(result != "collateral", "collateral origin in clean epoch")
        row.update(disposition=result, end_ns=self.now())
        self.done.add(task.task_id)
        self.journal(row)


class _SignaledInbox(Inbox):
    def __init__(self, now):
        super().__init__(now)
        self.ready = threading.Event()

    def arrive(self, offer):
        super().arrive(offer)
        self.ready.set()


def _service(directory, case, raw, journal):
    setup = time.monotonic_ns()
    origin = setup

    def now():
        return time.monotonic_ns() - origin

    controller = ObservedController(directory / "ledger.sqlite", clock=now)
    for source in sorted({offer.source for offer in case.plan.offers}):
        controller.register_job(source, "tenant", SINK)
    origin = time.monotonic_ns()
    inbox = _SignaledInbox(now)
    raw.update(setup_ns=origin - setup, arrivals=inbox.arrivals, changes=inbox.changes, decisions=[])
    dispatcher = Dispatcher(directory, controller, case.engine, case.policy, now, journal)
    with dispatcher.stack, ThreadPoolExecutor(max_workers=2) as producers:
        arrivals = producers.submit(publish_offers, case.plan, inbox)
        changes = producers.submit(publish_changes, case.plan, inbox, controller.revoke_job)
        while len(dispatcher.done) < len(case.plan.offers):
            inbox.ready.clear()
            view = inbox.view()
            if len(view.arrived) > len(dispatcher.done):
                dispatcher.dispatch(view, raw["decisions"])
            elif arrivals.done():
                arrivals.result()
                check(len(inbox.view().arrived) == len(case.plan.offers), "incomplete arrivals")
            else:
                inbox.ready.wait(0.05)
        arrivals.result()
        changes.result()
        raw["shutdown_begin_ns"] = now()
    raw["shutdown_end_ns"] = now()


def run(directory, case):
    from .baseline_audit import reconcile
    directory.mkdir(parents=True, exist_ok=False)
    raw = {"case": case.name, "manifest": case.manifest(), "source_sha256": source_hashes(),
           "complete": False}
    _write(directory / "observations.json", raw)
    try:
        raw["before"] = snapshot()
        check(all(raw["before"][k] == v for k, v in LIMITS.items()), "wrong resource limits")
        try:
            with (directory / "decisions.jsonl").open("x") as stream:
                def journal(row):
                    stream.write(json.dumps(row, allow_nan=False) + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())

                _service(directory, case, raw, journal)
        finally:
            raw["after"] = snapshot()
        result = reconcile(directory, case, raw)
        check(raw["source_sha256"] == source_hashes(), "implementation changed")
        _write(directory / "results.json", result)
        raw["complete"] = True
        return result
    except Exception as error:
        raw["failure"] = repr(error)
        raise
    finally:
        _write(directory / "observations.json", raw)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = run(args.output, resolve(args.case))
    except AuditError as error:
        print(f"Audit failed: {error}", flush=True)
        return 2
    print(json.dumps(result["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
