"""Selected time deviations with real payloads, immutable captures and SQLite."""

import argparse
import json
from pathlib import Path

from cohortguard.deadline import check
from cohortguard.resources import snapshot, summarize
from .drain_fixture import Store, save
from .drain_inputs import EVENTS, TARGETS
from .margin_inputs import RULES, charge, grid, overrun
from .margin_policy import Dispatcher, serve

# Derived by margin_screen from the frozen first-match criteria.
SELECTED = {"save": (6, 1, "s0"),
            "loss": (17, 14, "s3"),
            "forced": (8, 1, "s1"),
            "retry": (7, 6, "r0")}


def registry():
    jobs = list(grid())
    cases = []
    for family, (index, event, stressed) in SELECTED.items():
        for profile in ("exact", stressed):
            for rule in RULES:
                cases.append(dict(case=f"case-{len(cases):03}", family=family, index=index, profile=profile,
                                  jobs=jobs[index], changes=EVENTS[event], rule=rule))
    return json.loads(json.dumps(cases))


class TimedStore(Store):
    def __init__(self, directory, spec, size):
        self.profile = spec["profile"]
        changes = [(s, 4 * tick) for s, tick in spec["changes"]]
        # Same preparation as the uncharged store, at time zero.
        super().__init__(directory, dict(spec, changes=changes), size)

    def regenerate(self, i, start, delay):
        slot, task, target = f"slot-{i}", f"q{i}", TARGETS[i]
        epoch = self.controller.start_worker(slot)
        check(epoch == 2, "expected a clean second epoch")
        passes = self.jobs[i][1]
        value = self.read(slot, epoch, target, passes)
        self.withdrawn(start + 4 * (3 + passes) + delay)
        data = json.dumps(dict(task_id=task, source=target, value=value), sort_keys=True).encode()
        result = self.controller.capture_artifact(slot, epoch, target, data, f"{task}-1")
        check(result["reason"] == "captured", "retry not captured")
        check(self.controller.retire_worker(slot, epoch)["allowed"], "retirement failed")

    def execute(self, i, retry, start):
        check(start == self.clock.tick, "dispatch clock mismatch")
        delay = overrun(self.profile, i, retry)
        if retry:
            self.regenerate(i, start, delay)
        end = self.clock.tick + 4 * self.jobs[i][2] + (0 if retry else delay)
        self.withdrawn(end)
        task = f"q{i}"
        result = self.controller.commit_artifact(f"{task}-{retry}", "report-store", task)
        if result["allowed"]:
            check(not result["replayed"] and result["reason"] == "committed", "duplicate effect")
        else:
            check(result["reason"] == "source_revoked", "unexpected refusal")
        return end, result["reason"]


def execute(directory, spec, size):
    directory.mkdir()
    store = TimedStore(directory, spec, size)
    dispatcher = Dispatcher(spec["jobs"], charge(spec["profile"]))
    trace, _ = serve(dispatcher, spec["rule"], store)
    if store.events:
        store.withdrawn(store.events[-1][1])
    check(len(store.revoked) == len(spec["changes"]), "missed change")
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
