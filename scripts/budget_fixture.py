"""Exercise all six actions at each selected service-overrun witness."""

import argparse
import json
from pathlib import Path

from cohortguard.deadline import check
from cohortguard.resources import snapshot, summarize
from .budget_queues import queues, scenario
from .ring_fixture import RingService, save
from .ring_policy import ACTIONS, rotations


# Selected by budget_screen and checked independently against the frozen rows.
SELECTED = {"gain": (42, "q0", ("C", 34)),
            "rescue": (27, "q3", ("C", 36)),
            "outside": (0, "ends", ("B", 34))}


def registry():
    inputs = list(queues())
    cases = []
    for family, (index, profile, event) in SELECTED.items():
        for p in ("nominal", profile):
            ready = scenario(inputs[index], p)
            for old in rotations(ready.names):
                for change in (None, event):
                    for action in ACTIONS:
                        cases.append(dict(case=f"case-{len(cases):03}", family=family, index=index,
                                          profile=p, names=ready.names, old=old, change=change,
                                          action=action, jobs=ready.jobs, focus_deadline=ready.focus_deadline))
    return json.loads(json.dumps(cases))


def execute(directory, spec, state_kib):
    directory.mkdir()
    service = RingService(directory, spec, state_kib)
    homes = spec["names"][:3]
    service.prepare(homes, spec["old"])
    action = spec["action"]
    check(action in ACTIONS, "invalid action")
    service.report("focus", spec["names"][3], 1, spec["focus_deadline"],
                   int(action[-1]), action.startswith("clean"))
    service.advance(2)
    for i, (source, work, deadline) in enumerate(spec["jobs"]):
        slot = homes.index(source)
        service.report(f"q{i}", source, work, deadline, slot, source not in service.inputs[slot])
    # The event may fall after the final report in a faster arm. Keep the
    # observed end of service while publishing it on the same authority route.
    end = service.timer.tick
    if spec["change"] and spec["change"][1] > end:
        service.advance(spec["change"][1] - end)
    check(bool(service.revoked) == bool(spec["change"]), "undelivered change")
    save(directory / "trace.json", dict(case=spec["case"], end_tick=end, change=spec["change"],
                                      evictions=service.evictions, refreshes=service.refreshes,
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
