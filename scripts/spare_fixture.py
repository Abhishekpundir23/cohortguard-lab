"""Local synthetic report service. Real computation, serial changes, no deadline sleeps."""

import argparse
import json
from pathlib import Path
from time import monotonic_ns, process_time_ns

from cohortguard.deadline import check
from cohortguard.report_fixture import compute_report, make_fixture
from cohortguard.resources import snapshot, summarize
from .drain_inputs import SOURCES, TARGETS
from .placement_fixture import save
from .spare_inputs import PROFILES, registry
from .spare_policy import Queue
from .writer_gate import Gate, TimedController


class Service:
    """Trusted recipe and broker. The planner supplies only an optional index."""

    def __init__(self, directory, jobs, profile, size):
        check(profile in PROFILES and size in (1, 4096), "unsupported case")
        self.jobs = jobs
        self.required = set()
        if profile == "required":
            for source in "XY":
                self.required.add(next(i for i, job in enumerate(jobs) if job[0] == source))
        self.events = []
        self.revoked = set()
        self.gate = Gate("fifo", monotonic_ns)
        self.broker = TimedController(directory / "ledger.sqlite", clock=monotonic_ns)
        self.broker.instrument(self.gate)
        for source in SOURCES:
            self.broker.register_job(source, "tenant", "report-store")
        self.mark("grants")
        self.pool = {s: make_fixture(s, size) for s in SOURCES}
        check(sum(f.byte_count for f in self.pool.values()) == 8 * size * 1024, "bad pool")
        self.mark("pool")

    def mark(self, stage, *fields):
        self.events.append([stage, *fields, monotonic_ns()])

    def read(self, slot, epoch, source, passes):
        check(self.broker.observe_read(slot, epoch, source)["allowed"], "read refused")
        result = compute_report(self.pool[source], passes)
        self.mark("scan", source, passes)
        return result

    def capture(self, i, kind, isolated=False):
        aux, passes, _, _ = self.jobs[i]
        target, task, slot = TARGETS[i], f"q{i}", f"slot-{i}"
        original = kind == "original"
        if not original:
            check(kind in ("spare", "retry") and aux and i not in self.required,
                  "no target-only recipe")
        epoch = self.broker.start_worker(slot)
        check(epoch == (1 if original else 2), "wrong epoch")
        self.mark("start", i, kind)
        context = None
        if original and aux and (not isolated or i in self.required):
            extra = self.read(slot, epoch, aux, 1)
            if i in self.required:
                context = extra
        value = self.read(slot, epoch, target, passes)
        payload = json.dumps(dict(task_id=task, source=target, value=value, context=context),
                             sort_keys=True).encode()
        result = self.broker.capture_artifact(slot, epoch, target, payload, f"{task}-{kind}")
        check(result["reason"] == "captured", "capture failed")
        check(self.broker.retire_worker(slot, epoch)["allowed"], "retirement failed")
        self.mark("capture", i, kind)

    def publish(self, changes):
        for source in changes:
            check(self.broker.revoke_job(source)["reason"] == "job_revoked", "withdrawal failed")
            self.revoked.add(source)
            self.mark("revoke", source)

    def attempt(self, i, kind):
        task = f"q{i}"
        artifact = f"{task}-{kind}"
        frozen = self.broker.inspect_artifact(artifact)
        needed = {TARGETS[i]}
        if i in self.required:
            needed.add(self.jobs[i][0])
        check(frozen and needed.issubset(frozen["source_job_ids"]), "incomplete recipe")
        self.mark("inspect", i, kind)
        result = self.broker.commit_artifact(artifact, "report-store", task)
        if result["allowed"]:
            check(not result["replayed"] and result["reason"] == "committed", "duplicate")
        else:
            check(result["reason"] == "source_revoked", "unexpected refusal")
        self.mark("attempt", i, kind, result["reason"])
        return result["allowed"]


def execute(directory, spec, size):
    directory.mkdir()
    start, cpu = monotonic_ns(), process_time_ns()
    jobs, profile, rule = spec["jobs"], spec["profile"], spec["rule"]
    service = Service(directory, jobs, profile, size)
    queue = Queue.prepare(jobs, profile)
    variant = queue.choose(rule, spec["window"])
    service.mark("choose", variant)
    for i in range(len(jobs)):
        service.capture(i, "original", isolated=rule == "isolated")
    if variant >= 0:
        service.capture(variant, "spare")
    service.publish(spec["changes"])
    retry = []
    for i in queue.order:
        if not service.attempt(i, "spare" if i == variant else "original"):
            if i not in service.required and TARGETS[i] not in service.revoked:
                retry.append(i)
    for i in retry:
        service.capture(i, "retry")
        check(service.attempt(i, "retry"), "retry refused")
    trace = dict(spec=spec, size=size, start=start, events=service.events,
                 cpu_ns=process_time_ns() - cpu, transactions=service.gate.transactions,
                 ledger_bytes=(directory / "ledger.sqlite").stat().st_size)
    save(directory / "trace.json", trace)


def batch(directory):
    directory.mkdir(parents=True)
    before = snapshot()
    save(directory / "before.json", before)
    for spec in registry():
        execute(directory / spec["case"], spec, 4096)
        print(spec["case"], flush=True)
    after = snapshot()
    save(directory / "after.json", after)
    print(json.dumps(summarize(before, after), sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    batch(parser.parse_args().directory)
