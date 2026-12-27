"""Exercise placement choices with real report bytes and SQLite on a logical clock."""

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path

from cohortguard.deadline import check
from cohortguard.report_fixture import compute_report, make_fixture
from cohortguard.resources import snapshot, summarize
from cohortguard.temporal import TemporalController
from .placement_policy import ACTIONS, Ready
from .placement_screen import changes


def examples():
    # Diagnostic witnesses selected from the logic screen. No holdout claim.
    return {
        "three": Ready(tuple("ABC"), (("A", 1, 17), ("A", 1, 18), ("B", 1, 18)), 11),
        "four": Ready(tuple("ABC"), (("A", 1, 14), ("A", 1, 18), ("A", 1, 19), ("B", 1, 19)), 11),
    }


def registry():
    cases = []
    for family, ready in examples().items():
        for change in changes(ready.names):
            for action in ACTIONS:
                cases.append(dict(case=f"case-{len(cases):03}", family=family,
                                  **asdict(ready), change=change, action=action))
    return json.loads(json.dumps(cases))  # canonical JSON lists for replay


def save(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.write("\n")


@dataclass
class Clock:
    """The controller can read the tick without retaining the worker caches."""

    tick: int = 0

    def __call__(self):
        return self.tick


class Service:
    """One independent broker with two in-process synthetic worker caches."""

    def __init__(self, directory, spec, state_kib):
        self.timer = Clock()
        self.change = spec["change"]
        self.revoked = set()
        self.inputs = [{}, {}]
        self.epochs = [0, 0]
        self.state_kib = state_kib
        self.controller = TemporalController(directory / "ledger.sqlite", clock=self.timer)
        for source in spec["names"]:
            self.controller.register_job(source, "tenant", "report-store")
        self.reports = []

    def advance(self, ticks):
        # The broker alone knows the future event. Publish before any operation
        # at the same tick, including a read after a reset and a release.
        end = self.timer.tick + ticks
        if self.change and self.timer.tick < self.change[1] <= end:
            source, self.timer.tick = self.change
            check(self.controller.revoke_job(source)["reason"] == "job_revoked", "change failed")
            self.revoked.add(source)
        self.timer.tick = end

    def restart(self, index):
        name = f"slot-{index}"
        if self.epochs[index]:
            retired = self.controller.retire_worker(name, self.epochs[index])
            check(retired["allowed"], "failed retirement")
        self.inputs[index].clear()
        self.advance(1)
        self.epochs[index] = self.controller.start_worker(name)

    def attempt(self, row):
        slot, source, task = row["slot"], row["source"], row["task"]
        worker, epoch = f"slot-{slot}", self.epochs[slot]
        artifact = f"{task}-{len(row['attempts'])}"
        entry = dict(artifact=artifact, epoch=epoch, read_tick=self.timer.tick, end_tick=self.timer.tick,
                     origins=[], sequence=None)
        row["attempts"].append(entry)
        read = self.controller.observe_read(worker, epoch, source)
        entry["reason"] = read["reason"]
        if not read["allowed"]:
            check(read["reason"] == "job_revoked", "unexpected read denial")
            return "read_revoked"

        cache = self.inputs[slot]
        if source not in cache:
            cache[source] = make_fixture(source, self.state_kib)
            self.advance(2)
        value = compute_report(cache[source], row["work"])
        self.advance(row["work"])
        payload = json.dumps(dict(task_id=task, source=source, value=value), sort_keys=True).encode()
        captured = self.controller.capture_artifact(worker, epoch, source, payload, artifact)
        check(captured["reason"] == "captured", "missing capture")
        result = self.controller.commit_artifact(artifact, "report-store", task)
        entry.update(origins=sorted(cache), end_tick=self.timer.tick, reason=result["reason"],
                     sequence=result.get("sequence"))
        if result["allowed"]:
            check(result["reason"] == "committed" and not result["replayed"], "unexpected replay")
            row["ack"] = self.timer.tick
            return "stored"
        check(result["reason"] == "source_revoked", "unexpected release denial")
        return "required_revoked" if source in self.revoked else "collateral"

    def report(self, task, source, work, deadline, slot, reset):
        row = dict(task=task, source=source, work=work, deadline=deadline, slot=slot,
                   attempts=[], ack=None, credited=False, disposition="withdrawn")
        self.reports.append(row)
        if source in self.revoked:
            return
        if reset or self.revoked.intersection(self.inputs[slot]):
            self.restart(slot)
        status = self.attempt(row)
        if status == "collateral":
            self.restart(slot)
            status = self.attempt(row)
            check(status != "collateral", "unclean repair")
        row["disposition"] = status
        if status == "stored":
            origins = row["attempts"][-1]["origins"]
            row["credited"] = row["ack"] <= deadline and (
                not self.change or self.change[0] not in origins or row["ack"] < self.change[1])


def execute(directory, spec, state_kib):
    directory.mkdir()
    service = Service(directory, spec, state_kib)
    a, b, focus = spec["names"]
    service.report("warm0", a, 1, 4, 0, True)
    service.report("warm1", b, 1, 8, 1, True)
    check(service.timer.tick == 8 and all(r["credited"] for r in service.reports), "warmup failed")
    action = spec["action"]
    check(action in ACTIONS, "unknown action")
    service.report("focus", focus, 1, spec["focus_deadline"], int(action[-1]), action.startswith("clean"))
    service.advance(2)
    for i, (source, work, deadline) in enumerate(spec["jobs"]):
        slot = (a, b).index(source)
        service.report(f"q{i}", source, work, deadline, slot, source not in service.inputs[slot])
    check(bool(service.revoked) == bool(spec["change"]), "undelivered change")
    save(directory / "trace.json", dict(case=spec["case"], end_tick=service.timer.tick,
                                       change=spec["change"], reports=service.reports))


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
