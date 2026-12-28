"""Run all six placements for the diagnostic selected by the frozen ring plan."""

import argparse
import json
from pathlib import Path
import weakref

from cohortguard.deadline import check
from cohortguard.report_fixture import compute_report, make_fixture
from cohortguard.resources import snapshot, summarize
from .eviction_fixture import EvictingService
from .placement_fixture import save
from .ring_policy import ACTIONS, Ready, rotations
from .ring_screen import NAMES, changes


# Selected on modeled credits only. The independent recount re-derives this
# witness in enumeration order and checks the raw ledgers' companion traces.
DIAGNOSTIC = Ready(NAMES, (("A", 1, 31), ("B", 2, 31), ("E", 1, 36)), 30)


def registry():
    cases = []
    for old in rotations(NAMES):
        for change in changes(NAMES):
            for action in ACTIONS:
                cases.append(dict(case=f"case-{len(cases):03}", family="ring", names=NAMES,
                                  old=old, jobs=DIAGNOSTIC.jobs, focus_deadline=DIAGNOSTIC.focus_deadline,
                                  action=action, change=change))
    return json.loads(json.dumps(cases))


class RingService(EvictingService):
    """Three caches with lifetime read sets, managed by the same controller."""

    def __init__(self, directory, spec, state_kib):
        super().__init__(directory, spec, state_kib)
        self.inputs.append({})
        self.epochs.append(0)
        self.origins.append(set())
        self.refreshes = []

    def scan(self, slot, source):
        epoch = self.epochs[slot]
        read = self.controller.observe_read(f"slot-{slot}", epoch, source)
        check(read["allowed"], "private read denied")
        self.origins[slot].add(source)
        cache = self.inputs[slot]
        if source not in cache:
            cache[source] = make_fixture(source, self.state_kib)
            self.advance(2)
        value = compute_report(cache[source], 1)
        self.advance(1)
        return value

    def prepare(self, homes, old):
        for i, home in enumerate(homes):
            self.report(f"warm{i}", home, 1, 4 + 7 * i, i, True)
            cache, epoch, other = self.inputs[i], self.epochs[i], old[i]
            check(set(cache) == {home} and other != home, "bad warmup")
            value = self.scan(i, other)
            witness = weakref.ref(cache[other])
            del cache[other]
            check(witness() is None and self.epochs[i] == epoch, "eviction failed")
            self.evictions.append(dict(slot=i, old=other, epoch=epoch, tick=self.timer.tick,
                                       cache=sorted(cache), origins=sorted(self.origins[i]),
                                       released=True, old_value=value))
        for i, home in enumerate(homes):
            value = self.scan(i, home)
            self.refreshes.append(dict(slot=i, source=home, epoch=self.epochs[i],
                                       tick=self.timer.tick, value=value))
        check(self.timer.tick == 24 and all(r["credited"] for r in self.reports), "bad dispatch")


def execute(directory, spec, state_kib):
    directory.mkdir()
    service = RingService(directory, spec, state_kib)
    homes, focus = spec["names"][:3], spec["names"][3]
    service.prepare(homes, spec["old"])
    action = spec["action"]
    check(action in ACTIONS, "bad action")
    service.report("focus", focus, 1, spec["focus_deadline"], int(action[-1]), action.startswith("clean"))
    service.advance(2)
    for i, (source, work, deadline) in enumerate(spec["jobs"]):
        slot = homes.index(source)
        service.report(f"q{i}", source, work, deadline, slot, source not in service.inputs[slot])
    check(bool(service.revoked) == bool(spec["change"]), "undelivered change")
    save(directory / "trace.json", dict(case=spec["case"], end_tick=service.timer.tick,
                                       change=spec["change"], evictions=service.evictions,
                                       refreshes=service.refreshes, reports=service.reports))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    directory = parser.parse_args().directory
    directory.mkdir(parents=True, exist_ok=False)
    cases = registry()
    save(directory / "manifest.json", dict(cases=cases, state_kib=4096))
    before = snapshot()
    try:
        check((before["cpu.max"], before["memory.max"], before["pids.max"]) ==
              ("100000 100000", 268435456, 64), "wrong container limits")
        for spec in cases:
            execute(directory / spec["case"], spec, 4096)
            print(spec["case"], flush=True)
    finally:
        after = snapshot()
        save(directory / "resources.json", dict(before=before, after=after,
                                                summary=summarize(before, after)))


if __name__ == "__main__":
    main()
