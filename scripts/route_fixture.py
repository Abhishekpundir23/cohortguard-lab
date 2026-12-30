"""Serial Linux diagnostic for independently authorized representations."""

import argparse
import json
from pathlib import Path
from time import monotonic_ns, process_time_ns

from cohortguard.deadline import check
from cohortguard.resources import snapshot, summarize
from cohortguard.route_data import certify, compute, make_source
from .placement_fixture import save
from .route_inputs import GRANTS, registry
from .route_policy import OTHER, choose, service
from .writer_gate import Gate, TimedController


def intake(spec, small=False):
    """Trusted setup, outside request service. Do not cache computed answers."""
    pool = []
    costs = []
    for i, (_, size, _) in enumerate(spec["jobs"]):
        target, mib = "ABCDEF"[i], 1 if small else size
        begin = monotonic_ns()
        source = make_source(target, mib)
        loaded = monotonic_ns()
        certify(source, target, mib)
        checked = monotonic_ns()
        answers = [compute(source, route) for route in ("D", "V")]
        # Every block has a permutation of 1..251 followed by five known cents.
        n = mib * 1048576
        expected = (n, (31806 + 5 * i) * (n // 256))
        check(answers == [expected, expected], "representations do not match")
        end = monotonic_ns()
        costs.append(dict(target=target, bytes=len(source.detail), partitions=len(source.partitions),
                          load_ns=loaded - begin, certify_ns=checked - loaded,
                          compare_ns=end - checked, answers=answers))
        pool.append(source)
    return tuple(pool), costs


class Broker:
    """Trusted input selector. Only the controller can authorize an effect."""

    def __init__(self, path, jobs, pool):
        self.jobs, self.pool = jobs, pool
        self.events = []
        self.gate = Gate("fifo", monotonic_ns)
        self.store = TimedController(path, clock=monotonic_ns)
        self.store.instrument(self.gate)
        for grant in GRANTS:
            self.store.register_job(grant, "tenant", "report-store")
        self.revoked = set()
        self.mark("grants")

    def mark(self, stage, *items):
        self.events.append([stage, *items, monotonic_ns()])

    def origins(self, i, route):
        check(route in OTHER, "invalid route")
        return ("ABCDEF"[i], "DATA", route + self.jobs[i][0])

    def capture(self, i, kind, route):
        slot, target = f"slot-{i}", "ABCDEF"[i]
        epoch = self.store.start_worker(slot)
        check(epoch == (1 if kind == "original" else 2), "unexpected epoch")
        self.mark("start", i, kind, route)
        for source in self.origins(i, route):
            check(self.store.observe_read(slot, epoch, source)["allowed"], "unauthorized input")
            self.mark("read", source)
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

    def publish(self, changes):
        for grant in changes:
            check(self.store.revoke_job(grant)["reason"] == "job_revoked", "withdrawal failed")
            self.revoked.add(grant)
            self.mark("revoke", grant)

    def attempt(self, i, kind, route):
        artifact = f"q{i}-{kind}"
        frozen = self.store.inspect_artifact(artifact)
        check(frozen and frozen["job_id"] == "ABCDEF"[i] and
              set(frozen["source_job_ids"]) == set(self.origins(i, route)), "wrong provenance")
        self.mark("validate", i, kind, route)
        reply = self.store.commit_artifact(artifact, "report-store", f"q{i}")
        self.mark("attempt", i, kind, route, reply["reason"])
        if reply["allowed"]:
            check(reply["reason"] == "committed" and not reply["replayed"], "duplicate")
        else:
            check(reply["reason"] == "source_revoked", "unexpected denial")
        return reply["allowed"]

    def deliver(self, i, plan):
        routes, spare = plan
        route, kind = routes[i], "original"
        alternate = OTHER[route]
        group = self.jobs[i][0]
        if i == spare and route + group in self.revoked and alternate + group not in self.revoked:
            route, kind = alternate, "spare"
        if self.attempt(i, kind, route):
            return
        if self.revoked.isdisjoint(self.origins(i, alternate)):
            self.capture(i, "retry", alternate)
            check(self.attempt(i, "retry", alternate), "unexpected retry failure")


def execute(directory, spec, pool, small=False):
    directory.mkdir()
    path = directory / "ledger.sqlite"
    jobs, rule = spec["jobs"], spec["rule"]
    check(len(pool) == len(jobs) == 6 and all(
        s.target == "ABCDEF"[i] and len(s.detail) == (1 if small else jobs[i][1]) * 1048576
        for i, s in enumerate(pool)), "pool mismatch")
    setup = monotonic_ns()
    broker = Broker(path, jobs, pool)
    start_cpu = process_time_ns()
    request = monotonic_ns()
    plan = choose(jobs, rule)
    broker.mark("choose", *plan)
    routes, spare = plan
    for i, route in enumerate(routes):
        broker.capture(i, "original", route)
    if spare >= 0:
        broker.capture(spare, "spare", OTHER[routes[spare]])
    broker.publish(spec["changes"])
    dispatch = monotonic_ns()
    order = service(jobs, plan, broker.revoked, dispatch - request, rule == "cheap")[0]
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
    pools, observations = {}, {}
    for spec in cases:
        index = spec["index"]
        if index not in pools:
            pools[index], observations[index] = intake(spec)
    save(directory / "ingestion.json", observations)
    for spec in cases:
        execute(directory / spec["case"], spec, pools[spec["index"]])
        print(spec["case"], flush=True)
    after = snapshot()
    save(directory / "after.json", after)
    print(json.dumps(summarize(json.loads((directory / "before.json").read_text()), after),
                     sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    batch(parser.parse_args().directory)
