"""Exercise notice, input and release barriers on an actual SQLite report store."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from threading import current_thread
from time import monotonic_ns as now, process_time_ns

from cohortguard.deadline import check
from cohortguard.handoff import HandoffController, Notices
from cohortguard.resources import snapshot, summarize
from .handoff_inputs import registry
from .placement_fixture import save
from .route_fixture import intake
from .route_inputs import GRANTS
from .writer_gate import Gate, TimedController


class Instrumented(TimedController, HandoffController):
    inside = gap = None

    def _now(self):
        # The final sample for a successful check is under the notice lock.
        self.sample = super()._now()
        return self.sample

    def _record(self, connection, kind, **data):
        seq = super()._record(connection, kind, **data)
        if kind == "read" and self.inside:
            self.first_read = now()
            hook, self.inside = self.inside, None
            hook()
        return seq

    def _after_grant_check(self):
        self.checked = now()
        if self.gap:
            hook, self.gap = self.gap, None
            hook()


class Schedule:
    """Only the publisher sees the scenario. Calls run on its own thread."""

    def __init__(self, executor, store, spec):
        self.executor = executor
        self.store = store
        self.spec = spec
        self.events = []
        self.book = Notices()
        self.committed = set()
        self.caller = current_thread()
        self.run("ready")
        store.inside = lambda: self.run("inside")
        store.gap = lambda: self.run("gap")

    def run(self, barrier):
        self.executor.submit(self._publish, barrier).result(timeout=30)

    def _publish(self, barrier):
        check(current_thread() is not self.caller, "publisher ran on service lane")
        phase = self.spec["phase"]
        if phase == barrier or (phase == "sent" and barrier == "resolve"):
            for token, name in self.spec["notices"]:
                start = now()
                fresh = self.book.announce(token, name)
                self.events.append(["notice" if fresh else "duplicate", token, name, start, now()])
        if ((barrier == "early" and phase in ("early", "late")) or
                (barrier == "resolve" and phase not in ("early", "late"))):
            for name in self.spec["changes"]:
                start = now()
                result = self.store.revoke_job(name)
                check(result["allowed"] and result["reason"] == "job_revoked", "withdrawal failed")
                self.committed.add(name)
                self.events.append(["revoke", 0, name, start, now()])
        if barrier == "resolve" and phase == "late":
            for token, name in self.spec["notices"]:
                start = now()
                check(self.book.announce(token, name), "delayed notice repeated")
                self.events.append(["notice", token, name, start, now()])
        if barrier == "resolve":
            for token, name in dict(self.spec["notices"]).items():
                start = now()
                self.book.settle(token, name)
                self.events.append(["settle" if name in self.committed else "abort",
                                    token, name, start, now()])


def report(target, route, data):
    if route == "V":
        count, total = sum(p.count for p in data), sum(p.total for p in data)
    else:
        count, total = len(data), sum(data)
    return json.dumps(dict(customer=target, snapshot="s1", count=count, total=total),
                      sort_keys=True).encode()


class Service:
    def __init__(self, store, publisher, jobs, pool, rule):
        self.store, self.publisher = store, publisher
        self.jobs, self.pool, self.rule = jobs, pool, rule
        self.events, self.checks = [], []

    def serve(self, i):
        target, group = "ABCDEF"[i], self.jobs[i][0]
        if self.attempt(i, 1, "V"):
            return
        # Route choice sees only completed withdrawals. The store checks again.
        for route in ("V", "D"):
            if self.publisher.committed.isdisjoint((target, "DATA", route + group)):
                check(self.attempt(i, 2, route), "failed clean recovery")
                return

    def attempt(self, i, epoch, route):
        slot, target = f"slot-{i}", "ABCDEF"[i]
        artifact, focus = f"q{i}-{epoch}", i == 0 and epoch == 1

        def log(kind, result, start):
            self.events.append([kind, i, epoch, route, result, start, now()])

        def handoff():
            self.store.checked = self.store.sample = None
            begin = now()
            result, data, matching = self.store.transfer(
                slot, epoch, target, self.jobs[i][0], route, self.pool,
                self.publisher.book, self.rule)
            log("transfer", result, begin)
            self.checks.append([self.store.checked, self.store.sample, matching])
            return result, data

        begin = now()
        check(self.store.start_worker(slot) == epoch, "wrong epoch")
        log("start", "started", begin)
        begin = now()
        decision = self.store.observe_report(slot, epoch, target, self.jobs[i][0], route)
        log("observe", decision["reason"], begin)
        payload = None
        if decision["allowed"]:
            if focus:
                self.publisher.run("early")
            result, data = handoff()
            if focus:
                self.publisher.run("resolve")
            if result == "park":
                check(data is None, "input handed out while waiting")
                result, data = handoff()
            if result == "sent":
                begin = now()
                payload = report(target, route, data)
                log("compute", len(payload), begin)
                begin = now()
                captured = self.store.capture_artifact(slot, epoch, target, payload, artifact)
                check(captured["allowed"] and not captured["replayed"], "failed capture")
                log("capture", captured["reason"], begin)
            else:
                check(result in ("cancel", "job_revoked") and data is None, "invalid suppression")
        else:
            check(not focus and decision["reason"] == "job_revoked", "unexpected read refusal")
        begin = now()
        retired = self.store.retire_worker(slot, epoch)
        check(retired["allowed"], "invalid retirement")
        log("retire", retired["reason"], begin)
        if payload is None:
            return False
        begin = now()
        reply = self.store.commit_artifact(artifact, "report-store", f"q{i}")
        log("commit", reply["reason"], begin)
        check(not reply["replayed"] and reply["reason"] ==
              ("committed" if reply["allowed"] else "source_revoked"), "bad release")
        return reply["allowed"]


def execute(directory, spec, pool, small=False):
    directory.mkdir()
    path = directory / "ledger.sqlite"
    setup = now()
    store = Instrumented(path, clock=now)
    gate = Gate("fifo", now)
    store.instrument(gate)
    for name in GRANTS:
        store.register_job(name, "tenant", "report-store")
    with ThreadPoolExecutor(max_workers=1) as executor:
        schedule = Schedule(executor, store, spec)
        service = Service(store, schedule, spec["jobs"], pool, spec["rule"])
        cpu = process_time_ns()
        request = now()
        service.serve(0)
        for i in sorted(range(1, 6), key=lambda i: (spec["jobs"][i][2], i)):
            service.serve(i)
        end = now()
        cpu = process_time_ns() - cpu
    save(directory / "trace.json", dict(
        spec=spec, small=small, setup=setup, request=request, end=end, cpu_ns=cpu,
        events=service.events, checks=service.checks, publisher=schedule.events,
        first_read=store.first_read,
        transactions=gate.transactions, disk=path.stat().st_size))


def batch(directory):
    directory.mkdir(parents=True)
    cases = registry()
    before = snapshot()
    save(directory / "before.json", before)
    pool, ingestion = intake(cases[0])
    save(directory / "ingestion.json", ingestion)
    for spec in cases:
        execute(directory / spec["case"], spec, pool)
        print(spec["case"], flush=True)
    after = snapshot()
    save(directory / "after.json", after)
    print(json.dumps(summarize(before, after), sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    batch(parser.parse_args().directory)
