"""Record writer admission, grant updates and report outcomes on the same clock."""

import argparse
from pathlib import Path
from threading import Barrier, Thread
from time import get_clock_info, monotonic_ns

from cohortguard.deadline import check
from cohortguard.resources import snapshot, summarize
from cohortguard.wall_clock import Change, Inbox, wait_until
from .drain_fixture import Store, save
from .live_fixture import Clock, serve
from .writer_gate import Gate, TimedController, equivalence
from .writer_inputs import registry


def execute(directory, spec, size):
    directory.mkdir()
    before = monotonic_ns()
    # Startup uses the established fixture at time zero, without scripted events.
    store = Store(directory, dict(jobs=spec["jobs"], changes=[]), size)
    clock = Clock()
    gate = Gate(spec["mode"], clock)
    store.controller = TimedController(directory / "ledger.sqlite", clock=clock)
    store.controller.instrument(gate)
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
        save(directory / "writers.json", gate.transactions)
    if errors:
        raise errors[0]


def batch(directory, size=4096):
    from .writer_replay import verify_case

    check(equivalence()["max_waiters"] == 1, "priority is distinct")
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
