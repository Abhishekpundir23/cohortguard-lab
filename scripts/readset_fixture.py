"""Compare the same trusted report broker with two observation boundaries."""

import argparse
import json
from pathlib import Path
from time import monotonic_ns, process_time_ns

from cohortguard.deadline import check
from cohortguard.readset import ReadSetController
from cohortguard.resources import snapshot, summarize
from cohortguard.route_data import compute
from .placement_fixture import save
from .readset_inputs import RULES, registry
from .route_fixture import Broker, intake
from .route_inputs import GRANTS
from .writer_gate import Gate, TimedController


class TimedSet(TimedController, ReadSetController):
    """Use identical FIFO and SQLite timing for both paths."""


class ReportBroker(Broker):
    def __init__(self, path, jobs, pool, rule):
        check(rule in RULES, "unknown observation rule")
        self.rule = rule
        self.jobs, self.pool = jobs, pool
        self.events = []
        self.gate = Gate("fifo", monotonic_ns)
        self.store = TimedSet(path, clock=monotonic_ns)
        self.store.instrument(self.gate)
        for grant in GRANTS:
            self.store.register_job(grant, "tenant", "report-store")
        self.revoked = set()
        self.mark("grants")

    def capture(self, i, kind, route):
        slot, target = f"slot-{i}", "ABCDEF"[i]
        epoch = self.store.start_worker(slot)
        check(epoch == (1 if kind == "original" else 2), "unexpected epoch")
        self.mark("start", i, kind, route)
        origins = self.origins(i, route)
        if self.rule == "serial":
            for source in origins:
                check(self.store.observe_read(slot, epoch, source)["allowed"], "unauthorized input")
        else:
            decision = self.store.observe_report(slot, epoch, target, self.jobs[i][0], route)
            check(decision["allowed"], "unauthorized input")
        self.mark("reads", list(origins))
        source = self.pool[i]
        check(source.target == target and source.snapshot == "s1", "wrong snapshot")
        count, total = compute(source, route)
        payload = json.dumps(dict(customer=target, snapshot="s1", count=count, total=total),
                             sort_keys=True).encode()
        self.mark("compute", i, route)
        result = self.store.capture_artifact(slot, epoch, target, payload, f"q{i}-{kind}")
        check(result["reason"] == "captured", "capture failed")
        check(self.store.retire_worker(slot, epoch)["allowed"], "retirement failed")
        self.mark("capture", i, kind, route)


def execute(directory, spec, pool, small=False):
    directory.mkdir()
    path = directory / "ledger.sqlite"
    jobs, rule = spec["jobs"], spec["rule"]
    check(len(pool) == len(jobs) == 6 and all(
        s.target == "ABCDEF"[i] and len(s.detail) == (1 if small else jobs[i][1]) * 1048576
        for i, s in enumerate(pool)), "pool mismatch")
    setup = monotonic_ns()
    broker = ReportBroker(path, jobs, pool, rule)
    start_cpu = process_time_ns()
    request = monotonic_ns()
    plan = ("VVVVVV", -1)
    broker.mark("choose", *plan)
    for i, route in enumerate(plan[0]):
        broker.capture(i, "original", route)
    broker.publish(spec["changes"])
    dispatch = monotonic_ns()
    order = sorted(range(6), key=lambda i: (jobs[i][2], i))
    broker.mark("schedule", order)
    for i in order:
        broker.deliver(i, plan)
    cpu = process_time_ns() - start_cpu
    save(directory / "trace.json", dict(spec=spec, small=small, setup=setup, request=request,
                                       dispatch=dispatch, cpu_ns=cpu, events=broker.events,
                                       transactions=broker.gate.transactions, disk=path.stat().st_size))


def batch(directory):
    directory.mkdir(parents=True)
    cases = registry()
    save(directory / "before.json", snapshot())
    current, observations = None, {}
    for spec in cases:
        index = spec["index"]
        if index != current:
            pool = None  # Release the previous queue before allocating the next.
            pool, observations[index] = intake(spec)
            current = index
        execute(directory / spec["case"], spec, pool)
        print(spec["case"], flush=True)
    save(directory / "ingestion.json", observations)
    after = snapshot()
    save(directory / "after.json", after)
    print(json.dumps(summarize(json.loads((directory / "before.json").read_text()), after),
                     sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    batch(parser.parse_args().directory)
