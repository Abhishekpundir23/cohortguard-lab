"""One report service lane and an independent grant publisher on a common clock."""

import argparse
import json
from pathlib import Path
from threading import Barrier, Thread
from time import get_clock_info, monotonic_ns

from cohortguard.deadline import check
from cohortguard.report_fixture import compute_report
from cohortguard.resources import snapshot, summarize
from cohortguard.temporal import TemporalController
from cohortguard.wall_clock import Change, Inbox, wait_until
from .drain_fixture import Store, save
from .drain_inputs import TARGETS
from .live_inputs import registry
from .live_policy import Dispatcher


class Clock:
    origin = None

    def start(self):
        self.origin = monotonic_ns()

    def __call__(self):
        return monotonic_ns() - self.origin


def attempt(controller, pool, jobs, i, retry, now, calls, refusals):
    """An action never consults the publisher. The store decides every release."""
    task, slot, target = f"q{i}", f"slot-{i}", TARGETS[i]
    artifact = f"{task}-{retry}"
    if retry:
        start = now()
        epoch = controller.start_worker(slot)
        calls.append(["start", start, now(), "ok"])
        check(epoch == 2, "unexpected retry epoch")
        start = now()
        read = controller.observe_read(slot, epoch, target)
        end = now()
        check(read["reason"] == ("read_recorded" if read["allowed"] else "job_revoked"),
              "unexpected read result")
        calls.append(["read", start, end, "allowed" if read["allowed"] else "revoked"])
        if read["allowed"]:
            start = now()
            value = compute_report(pool[target], jobs[i][1])
            calls.append(["scan", start, now(), "ok"])
            data = json.dumps(dict(task_id=task, source=target, value=value), sort_keys=True).encode()
            start = now()
            result = controller.capture_artifact(slot, epoch, target, data, artifact)
            calls.append(["capture", start, now(), result["reason"]])
            check(result["reason"] == "captured", "unexpected capture result")
        start = now()
        retired = controller.retire_worker(slot, epoch)
        calls.append(["retire", start, now(), "ok"])
        check(retired["allowed"], "retirement failed")
        if not read["allowed"]:
            return
    start = now()
    result = controller.commit_artifact(artifact, "report-store", task)
    end = now()
    reason = result["reason"]
    calls.append(["store", start, end, reason])
    check(not result["replayed"] and reason == ("committed" if result["allowed"] else "source_revoked"),
          "unexpected release outcome")
    if not result["allowed"]:
        start = now()
        refusals.append([artifact, end, reason])
        calls.append(["record", start, now(), "ok"])
    return reason


def serve(store, inbox, now, rule, trace):
    start = now()
    dispatcher = Dispatcher(store.jobs)
    trace["init"] = [start, now()]
    trace["due"] = list(dispatcher.due)
    trace["promised"] = sorted(dispatcher.promised)
    pending = dict.fromkeys(range(6), 0)
    while pending:
        view = inbox.view()
        for i in tuple(pending):
            if TARGETS[i] in view.revoked:
                del pending[i]
        i = dispatcher.choose(rule, pending.copy(), view.now_ns, view.revoked) if pending else None
        decided = now()
        trace["views"].append([view.now_ns, sorted(view.revoked), decided])
        if i is None:
            check(not pending, "no dispatch")
            break
        retry = pending.pop(i)
        calls = []
        trace["actions"].append(dict(i=i, retry=retry, calls=calls))
        reason = attempt(store.controller, store.pool, store.jobs, i, retry, now, calls,
                         trace["refusals"])
        if not retry and reason == "source_revoked":
            pending[i] = 1


def execute(directory, spec, size):
    directory.mkdir()
    before = monotonic_ns()
    # Startup uses the established fixture at time zero, without scripted events.
    store = Store(directory, dict(jobs=spec["jobs"], changes=[]), size)
    clock = Clock()
    store.controller = TemporalController(directory / "ledger.sqlite", clock=clock)
    inbox = Inbox(clock)
    barrier = Barrier(2, action=clock.start, timeout=10)
    errors = []
    trace = dict(actions=[], views=[], refusals=[], changes=inbox.changes,
                 pool_bytes=sum(x.byte_count for x in store.pool.values()))

    def publish():
        try:
            barrier.wait()
            for source, due in spec["changes"]:
                wait_until(clock, due)
                inbox.revoke(Change(source, due), store.controller.revoke_job)
        except BaseException as exc:
            errors.append(exc)

    publisher = Thread(target=publish)
    publisher.start()
    try:
        barrier.wait()
        trace["prepare_ns"] = clock.origin - before
        serve(store, inbox, clock, spec["rule"], trace)
    finally:
        publisher.join()
        if clock.origin is not None:
            trace["elapsed_ns"] = clock()
        save(directory / "trace.json", trace)
    if errors:
        raise errors[0]


def batch(directory, size=4096):
    from .live_replay import verify_case

    check(size in (1, 4096), "unexpected input size")
    directory.mkdir(parents=True, exist_ok=False)
    cases = registry()
    save(directory / "manifest.json", dict(cases=cases, state_kib=size,
                                            clock=vars(get_clock_info("monotonic"))))
    completed = 0
    failures = []
    before = None
    try:
        if size == 4096:
            before = snapshot()
            check((before["cpu.max"], before["memory.max"], before["pids.max"]) ==
                  ("100000 100000", 268435456, 64), "wrong limits")
        for spec in cases:
            path = directory / spec["case"]
            execute(path, spec, size)
            verify_case(path, spec, size)
            completed += 1
            print(spec["case"], flush=True)
        if before is not None:
            after = snapshot()
            usage = summarize(before, after)
            save(directory / "resources.json", dict(before=before, after=after, summary=usage))
            check(not any(usage["memory_events_delta"].get(k, 0)
                          for k in ("oom", "oom_kill", "oom_group_kill", "max")),
                  "memory limit event")
    except BaseException as error:
        failures.append(dict(completed=completed, error=type(error).__name__,
                             remaining=[c["case"] for c in cases[completed:]]))
        if before is not None and not (directory / "resources.json").exists():
            save(directory / "partial-resources.json", dict(before=before, after=snapshot()))
        raise
    finally:
        save(directory / "failures.json", failures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    batch(parser.parse_args().directory)
