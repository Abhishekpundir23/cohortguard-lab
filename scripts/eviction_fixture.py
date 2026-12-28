"""Paired exposure histories with equal warm keys and physical cache eviction."""

import argparse
import json
from pathlib import Path
import weakref

from cohortguard.deadline import check
from cohortguard.report_fixture import compute_report, make_fixture
from cohortguard.resources import snapshot, summarize
from .placement_fixture import Service, save
from .placement_policy import ACTIONS


def histories(names):
    a, b, _, d = names
    return ((b, d), (d, a))


def changes(names):
    return (None,) + tuple((s, t) for t in (18, 21, 23) for s in names)


def examples():
    # Diagnostics. First a hand example, then a three-report contrast selected
    # from the grid where one of the unique best actions is a proactive reset.
    return {"share": (19, (("A", 1, 25), ("B", 1, 26))),
            "reset": (22, (("A", 1, 25), ("A", 1, 27), ("B", 1, 29)))}


def registry():
    names = tuple("ABCD")
    cases = []
    for family, (deadline, jobs) in examples().items():
        for old in histories(names):
            for change in changes(names):
                for action in ACTIONS:
                    cases.append(dict(case=f"case-{len(cases):03}", family=family, names=names,
                                      old=old, jobs=jobs, focus_deadline=deadline,
                                      action=action, change=change))
    return json.loads(json.dumps(cases))


class EvictingService(Service):
    """Cache eviction has no authority operation. Only retirement ends an epoch."""

    def __init__(self, directory, spec, state_kib):
        super().__init__(directory, spec, state_kib)
        self.origins = [set(), set()]
        self.evictions = []

    def restart(self, index):
        super().restart(index)
        self.origins[index].clear()

    def attempt(self, row):
        status = super().attempt(row)
        if status != "read_revoked":
            origins = self.origins[row["slot"]]
            origins.add(row["source"])
            # The parent's cache-only trace would omit a prior, evicted read.
            # Actual release has already been decided by the SQLite controller.
            row["attempts"][-1]["origins"] = sorted(origins)
        return status

    def report(self, task, source, work, deadline, slot, reset):
        reset = reset or bool(self.revoked.intersection(self.origins[slot]))
        super().report(task, source, work, deadline, slot, reset)

    def prefetch(self, slot, home, old, spare):
        cache, epoch = self.inputs[slot], self.epochs[slot]

        def observe(source):
            read = self.controller.observe_read(f"slot-{slot}", epoch, source)
            check(read["allowed"], "prefetch denied")
            self.origins[slot].add(source)

        check(set(cache) == {home} and old != home, "invalid warm state")
        observe(old)
        cache[old] = make_fixture(old, self.state_kib)
        old_value = compute_report(cache[old], 1)
        self.advance(3)
        # A, B and D each have exactly two authorized reads across both slots.
        # These private scans create no artifact or release charge.
        repeat = old if old == spare else home
        observe(repeat)
        repeat_value = compute_report(cache[repeat], 1)
        self.advance(1)
        witness = weakref.ref(cache[old])
        del cache[old]
        check(witness() is None and self.epochs[slot] == epoch, "fixture retained after eviction")
        self.evictions.append(dict(slot=slot, old=old, repeat=repeat, epoch=epoch, tick=self.timer.tick,
                                   cache=sorted(cache), origins=sorted(self.origins[slot]),
                                   released=True, old_value=old_value, repeat_value=repeat_value))


def execute(directory, spec, state_kib):
    directory.mkdir()
    service = EvictingService(directory, spec, state_kib)
    a, b, focus, spare = spec["names"]
    for slot, home in enumerate((a, b)):
        service.report(f"warm{slot}", home, 1, 4 + 8 * slot, slot, True)
        service.prefetch(slot, home, spec["old"][slot], spare)
    check(service.timer.tick == 16 and all(r["credited"] for r in service.reports), "bad warmup")
    action = spec["action"]
    check(action in ACTIONS, "bad action")
    service.report("focus", focus, 1, spec["focus_deadline"], int(action[-1]), action.startswith("clean"))
    service.advance(2)
    for i, (source, work, deadline) in enumerate(spec["jobs"]):
        slot = (a, b).index(source)
        service.report(f"q{i}", source, work, deadline, slot, source not in service.inputs[slot])
    check(bool(service.revoked) == bool(spec["change"]), "undelivered change")
    save(directory / "trace.json", dict(case=spec["case"], end_tick=service.timer.tick,
                                       change=spec["change"], evictions=service.evictions,
                                       reports=service.reports))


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
