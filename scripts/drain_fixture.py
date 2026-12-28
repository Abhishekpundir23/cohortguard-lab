"""Bounded, in-process report computation and escrow with synthetic service time."""

import argparse
from collections import deque
from itertools import islice
import json
from pathlib import Path

from cohortguard.deadline import check
from cohortguard.report_fixture import compute_report, make_fixture
from cohortguard.resources import snapshot, summarize
from cohortguard.temporal import TemporalController
from .drain_inputs import EVENTS, RULES, SOURCES, TARGETS, bursts
from .drain_policy import serve
from .placement_fixture import Clock, save

# First qualifying witnesses under the frozen protocol. Independently recounted.
SELECTED = {"gain": (0, 6), "loss": (10, 14), "promise": (17, 2), "interrupted": (1, 9)}


def registry():
    screen = list(islice(bursts(), 1024))
    cases = []
    for family, (i, event) in SELECTED.items():
        for changes in ((), EVENTS[event]):
            for rule in RULES:
                cases.append(dict(case=f"case-{len(cases):03}", family=family, index=i,
                                  jobs=screen[i], changes=changes, rule=rule))
    return json.loads(json.dumps(cases))


class Store:
    """Trusted source pool and clock. No release is granted by the scheduler."""

    def __init__(self, directory, spec, size):
        self.clock = Clock()
        self.controller = TemporalController(directory / "ledger.sqlite", clock=self.clock)
        self.jobs = spec["jobs"]
        self.events = deque(spec["changes"])
        self.revoked = set()
        self.pool = {}
        for source in SOURCES:
            self.controller.register_job(source, "tenant", "report-store")
            self.pool[source] = make_fixture(source, size)
        check(sum(item.byte_count for item in self.pool.values()) == 8 * size * 1024, "bad pool")
        for i in range(len(TARGETS)):
            self.capture(i, 0)

    def withdrawn(self, tick):
        check(tick >= self.clock.tick, "clock regression")
        while self.events and self.events[0][1] <= tick:
            source, self.clock.tick = self.events.popleft()
            check(self.controller.revoke_job(source)["reason"] == "job_revoked", "withdrawal failed")
            self.revoked.add(source)
        self.clock.tick = tick
        return frozenset(self.revoked)

    def read(self, slot, epoch, source, passes):
        check(self.controller.observe_read(slot, epoch, source)["allowed"], "unauthorized read")
        return compute_report(self.pool[source], passes)

    def capture(self, i, retry):
        aux, passes, _, _ = self.jobs[i]
        slot, task, target = f"slot-{i}", f"q{i}", TARGETS[i]
        epoch = self.controller.start_worker(slot)
        check(epoch == 1 + retry, "wrong worker epoch")
        if not retry and aux:
            self.read(slot, epoch, aux, 1)
        value = self.read(slot, epoch, target, passes)
        if retry:
            self.withdrawn(self.clock.tick + 3 + passes)
        report = json.dumps(dict(task_id=task, source=target, value=value), sort_keys=True).encode()
        result = self.controller.capture_artifact(slot, epoch, target, report, f"{task}-{retry}")
        check(result["reason"] == "captured", "capture failed")
        check(self.controller.retire_worker(slot, epoch)["allowed"], "retirement failed")

    def attempt(self, i, retry, start, end):
        check(start == self.clock.tick, "unexpected dispatch time")
        if retry:
            self.capture(i, 1)
        check(end - self.clock.tick == self.jobs[i][2], "wrong store charge")
        self.withdrawn(end)
        task = f"q{i}"
        result = self.controller.commit_artifact(f"{task}-{retry}", "report-store", task)
        if result["allowed"]:
            check(not result["replayed"] and result["reason"] == "committed", "duplicate effect")
        else:
            check(result["reason"] == "source_revoked", "unexpected denial")
        return result["reason"]


def execute(directory, spec, size):
    directory.mkdir()
    store = Store(directory, spec, size)
    trace = serve(spec["jobs"], spec["rule"], store)
    if store.events:
        store.withdrawn(store.events[-1][1])
    check(len(store.revoked) == len(spec["changes"]), "missing withdrawal")
    save(directory / "trace.json", trace)


def batch(directory, size=4096):
    if size not in (1, 4096):
        raise ValueError("unsupported fixture size")
    directory.mkdir(parents=True, exist_ok=False)
    cases = registry()
    save(directory / "manifest.json", dict(cases=cases, state_kib=size))
    before = snapshot() if size == 4096 else None
    try:
        if before is not None:
            check((before["cpu.max"], before["memory.max"], before["pids.max"]) ==
                  ("100000 100000", 268435456, 64), "wrong container limits")
        for spec in cases:
            execute(directory / spec["case"], spec, size)
            print(spec["case"], flush=True)
    finally:
        if before is not None:
            after = snapshot()
            save(directory / "resources.json", dict(before=before, after=after,
                                                    summary=summarize(before, after)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    batch(parser.parse_args().directory)
