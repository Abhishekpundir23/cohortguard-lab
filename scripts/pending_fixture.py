"""One independent publisher and one serial, nonpreemptive report lane."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from threading import Event, Lock, current_thread, local
from time import monotonic_ns as now, process_time_ns, sleep

from cohortguard.deadline import check
from cohortguard.handoff import HandoffController, Notices
from cohortguard.resources import snapshot, summarize
from .handoff_fixture import report
from .pending_inputs import INDICES, registry
from .pending_policy import affected, edf, plan, route_for
from .placement_fixture import save
from .route_fixture import intake
from .route_inputs import GRANTS
from .writer_gate import Gate, TimedController


class Store(TimedController, HandoffController):
    def instrument(self, gate):
        super().instrument(gate)
        self.samples = local()

    def _now(self):
        self.samples.last = super()._now()
        return self.samples.last

    def _after_grant_check(self):
        self.samples.checked = now()


class Channel:
    """Visibility and dispatch are serialized separately from the SQLite writer."""

    def __init__(self):
        self.ready = Event()
        self.begin = Event()
        self.lock = Lock()
        self.book = Notices()
        self.settled = None
        self.launches = []

    def dispatch(self, i):
        with self.lock:
            stop = self.settled is not None
            self.launches.append([i, now(), stop])
            return not stop


def publish(channel, store, spec, events):
    check(current_thread() is not store.service, "expected independent publisher")
    notice = spec["notice"]
    delayed = spec["scenario"] == "delayed"

    def action(kind):
        start = now()
        if kind == "notice":
            check(channel.book.announce(1, notice), "repeated announcement")
        elif kind == "revoke":
            reply = store.revoke_job(notice)
            check(reply["allowed"] and reply["reason"] == "job_revoked", "withdrawal failed")
        else:
            channel.book.settle(1, notice)
        events.append([kind, 1, notice, start, now()])

    action("revoke" if delayed else "notice")
    channel.ready.set()
    check(channel.begin.wait(30), "missing handoff")
    target = channel.origin + spec["delay_ns"]
    while (left := target - now()) > 0:
        sleep(left / 1_000_000_000)
    if delayed:
        action("notice")
    elif spec["changes"]:
        action("revoke")
    with channel.lock:
        action("settle" if spec["changes"] else "abort")
        channel.settled = now()
    return set(spec["changes"])


class Service:
    def __init__(self, store, channel, jobs, pool, rule):
        self.store, self.channel = store, channel
        self.jobs, self.pool, self.rule = jobs, pool, rule
        self.events, self.checks = [], []

    def log(self, worker, kind, result, start):
        self.events.append([kind, *worker, result, start, now()])

    def start(self, worker):
        i, epoch, route = worker
        slot = f"slot-{i}"
        begin = now()
        check(self.store.start_worker(slot) == epoch, "wrong epoch")
        self.log(worker, "start", "started", begin)
        begin = now()
        reply = self.store.observe_report(slot, epoch, "ABCDEF"[i], self.jobs[i][0], route)
        self.log(worker, "observe", reply["reason"], begin)
        check(reply["allowed"] or reply["reason"] == "job_revoked", "unexpected observation")
        return reply["allowed"]

    def transfer(self, worker):
        i, epoch, route = worker
        samples = self.store.samples
        samples.checked = samples.last = None
        begin = now()
        result, data, matching = self.store.transfer(
            f"slot-{i}", epoch, "ABCDEF"[i], self.jobs[i][0], route, self.pool,
            self.channel.book, "cancel" if self.rule == "cancel" else "park")
        self.log(worker, "transfer", result, begin)
        self.checks.append([samples.checked, samples.last, matching])
        check((result == "sent") == (data is not None), "handoff mismatch")
        return result, data

    def retire(self, worker):
        i, epoch, _ = worker
        begin = now()
        reply = self.store.retire_worker(f"slot-{i}", epoch)
        self.log(worker, "retire", reply["reason"], begin)
        check(reply["allowed"], "failed retirement")

    def deliver(self, worker, data):
        i, epoch, route = worker
        target, artifact = "ABCDEF"[i], f"q{i}-{epoch}"
        begin = now()
        payload = report(target, route, data)
        self.log(worker, "compute", len(payload), begin)
        begin = now()
        reply = self.store.capture_artifact(f"slot-{i}", epoch, target, payload, artifact)
        self.log(worker, "capture", reply["reason"], begin)
        check(reply["allowed"] and not reply["replayed"], "unexpected capture")
        self.retire(worker)
        begin = now()
        reply = self.store.commit_artifact(artifact, "report-store", f"q{i}")
        self.log(worker, "commit", reply["reason"], begin)
        check(reply["allowed"] and not reply["replayed"], "unexpected release")

    def serve(self, i, epoch=1, route=None):
        worker = i, epoch, route or route_for(self.jobs, i)
        if not self.start(worker):
            self.retire(worker)
            check(i and epoch == 1 and worker[2] == "V", "unexpected refusal")
            return self.serve(i, 2, "D")
        result, data = self.transfer(worker)
        check(result == "sent", "unexpected suppression")
        self.deliver(worker, data)

    def run(self, submit):
        first = (0, 1, "V")
        check(self.start(first), "missing initial authority")
        future, notice = submit()
        check(self.channel.ready.wait(30), "publisher failed to initialize")
        result, data = self.transfer(first)
        self.channel.origin = now()
        self.channel.begin.set()
        begin = now()
        self.plan = plan(self.jobs, notice, self.rule) if result in ("cancel", "park") else []
        self.decision = [begin, now()]
        done = set()
        if result == "cancel":
            self.retire(first)
        for i in self.plan:
            check(i in range(1, 6) and i not in done and not affected(self.jobs, i, notice),
                  "invalid early job")
            if not self.channel.dispatch(i):
                break
            self.serve(i)
            done.add(i)

        if result != "sent":
            changes = future.result(timeout=30)
            if result == "park":
                result, data = self.transfer(first)
            if result != "sent":
                check(result in ("job_revoked", "cancel"), "unexpected pending state")
                if result != "cancel":
                    self.retire(first)
                if "A" not in changes:
                    self.serve(0, 2, "D" if "V" + self.jobs[0][0] in changes else "V")
        if result == "sent":
            self.deliver(first, data)
        for i in edf(self.jobs):
            if i not in done:
                self.serve(i)
        future.result(timeout=30)


def execute(directory, spec, pool, small=False):
    directory.mkdir()
    path = directory / "ledger.sqlite"
    setup = now()
    store, gate = Store(path, clock=now), Gate("fifo", now)
    store.instrument(gate)
    for name in GRANTS:
        store.register_job(name, "tenant", "report-store")
    channel, events = Channel(), []
    with ThreadPoolExecutor(max_workers=1) as executor:
        def submit():
            return executor.submit(publish, channel, store, spec, events), spec["notice"]

        service = Service(store, channel, spec["jobs"], pool, spec["rule"])
        cpu, request = process_time_ns(), now()
        service.run(submit)
        end = now()
        cpu = process_time_ns() - cpu
    save(directory / "trace.json", dict(
        spec=spec, small=small, setup=setup, request=request, end=end, cpu_ns=cpu,
        origin=channel.origin, settled=channel.settled, publisher=events,
        events=service.events, checks=service.checks, transactions=gate.transactions,
        plan=service.plan, launches=channel.launches, decision=service.decision,
        disk=path.stat().st_size))


def batch(directory):
    directory.mkdir(parents=True)
    cases = registry()
    before = snapshot()
    save(directory / "before.json", before)
    sources = {i: intake(next(s for s in cases if s["index"] == i)) for i in INDICES}
    save(directory / "ingestion.json", {str(i): records for i, (_, records) in sources.items()})
    for spec in cases:
        execute(directory / spec["case"], spec, sources[spec["index"]][0])
        print(spec["case"], flush=True)
    after = snapshot()
    save(directory / "after.json", after)
    print(json.dumps(summarize(before, after), sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    batch(parser.parse_args().directory)
