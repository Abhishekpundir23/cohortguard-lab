"""Execute selected reply orders on fresh SQLite stores using logical ticks."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from cohortguard.deadline import check
from cohortguard.handoff import HandoffController, Notices
from cohortguard.resources import snapshot, summarize
from cohortguard.temporal_audit import audit
from .handoff_fixture import report
from .pause_replay import analyze, inputs
from .placement_fixture import save
from .route_fixture import intake
from .route_inputs import GRANTS
from .route_ledger import _payload

MODES = ("original", "pause", "withdraw")
BOUNDARIES = ("observe", "compute", "retire", "commit")


def schedule(trace, analysis):
    """Locate the chosen pause without moving any earlier authority operation."""
    move = analysis["results"]["boundary"]["moves"]["0"]
    i = analysis["window"]["job"]
    events = trace["events"]
    cut = trace["request"] + move["cut_ns"]
    start, = [n for n, e in enumerate(events) if e[1] == i and e[-2] == cut]
    stop, = [n + 1 for n, e in enumerate(events) if e[1] == i and e[0] == "commit"]
    resume, = [n + 1 for n, e in enumerate(events) if e[1] == move["after"] and e[0] == "commit"]
    check(start < stop < resume and cut >= trace["settled"]
          and events[start][0] in BOUNDARIES and all(e[1] == i for e in events[start:stop]),
          "unsupported pause")
    grant, = [t for t in trace["transactions"] if t["lane"] == "grant"]
    before = grant["ticket"] - len(GRANTS)
    writes = [n for n, e in enumerate(events) if e[0] != "compute"]
    revoke = writes[before]
    check(2 < revoke < start and grant["released"] <= cut, "move crosses withdrawal")
    spec = trace["spec"]
    check(spec["changes"] == [spec["notice"]] and spec["notice"] == "V" + spec["jobs"][0][0]
          and events[2][4] in ("park", "cancel"), "expected one matching withdrawal")
    return dict(start=start, stop=stop, resume=resume, revoke=revoke, job=i,
                after=move["after"], boundary=events[start][0])


class Replay:
    """Keep the worker and escrow identity unchanged across a single deferral."""

    def __init__(self, path, spec, pool):
        self.tick = 0
        self.calls, self.data, self.payload = [], {}, {}
        self.store = HandoffController(path, clock=lambda: self.tick)
        self.spec, self.book, self.pool = spec, Notices(), pool
        for name in GRANTS:
            self.tick += 1
            self.store.register_job(name, "tenant", "report-store")

    def publish(self, kind, name):
        self.tick += 1
        if kind == "announce":
            check(self.book.announce(1, name), "duplicate")
        elif kind == "settle":
            self.book.settle(1, name)
        else:
            check(kind == "revoke" and self.store.revoke_job(name)["allowed"], "failed withdrawal")
        self.calls.append([self.tick, kind, name])

    def perform(self, event, repeat=False):
        kind, i, epoch, route = event[:4]
        slot, target, group = f"slot-{i}", "ABCDEF"[i], self.spec["jobs"][i][0]
        worker = slot, epoch
        key = f"q{i}-{epoch}"
        self.tick += 1
        if kind == "start":
            check(self.store.start_worker(slot) == epoch, "changed epoch")
            value = "started"
        elif kind == "observe":
            value = self.store.observe_report(*worker, target, group, route)["reason"]
        elif kind == "transfer":
            mode = "cancel" if self.spec["rule"] == "cancel" else "park"
            value, data, _ = self.store.transfer(*worker, target, group, route, self.pool,
                                                 self.book, mode)
            if value == "sent":
                if repeat:
                    check(self.data[key] is data, "changed representation")
                self.data[key] = data
            else:
                check(data is None, "data returned on refusal")
                self.data.pop(key, None)
        elif kind == "compute":
            self.payload[key] = report(target, route, self.data.pop(key))
            value = len(self.payload[key])
        elif kind == "capture":
            value = self.store.capture_artifact(*worker, target, self.payload.pop(key), key)["reason"]
        elif kind == "retire":
            value = self.store.retire_worker(*worker)["reason"]
        else:
            check(kind == "commit", "unknown call")
            value = self.store.commit_artifact(key, "report-store", f"q{i}")["reason"]
        self.calls.append([self.tick, "revalidate" if repeat else kind, i, epoch, route, value])
        return value


def inspect(path, spec, events, denied=None, small=False):
    """Bind every output to the full recorded history and an independent byte recipe."""
    check(audit(path)["status"] == "ok", "disputed history")
    expected = {}
    for kind, i, epoch, route, *_ in events:
        if kind == "commit" and i != denied:
            group, mib, _ = spec["jobs"][i]
            expected[f"q{i}"] = ("ABCDEF"[i], f"slot-{i}", epoch, f"q{i}-{epoch}",
                                 "report-store", _payload(i, 1 if small else mib), route + group)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        changes = {name for name, in db.execute("SELECT job_id FROM jobs WHERE revoked=1")}
        check(changes == set(spec["changes"]) | (set() if denied is None else {"ABCDEF"[denied]}),
              "changed authority")
        observed = {}
        for key, *values in db.execute("""
                SELECT effect_id,job_id,worker_id,epoch,artifact_id,destination,payload
                FROM effects JOIN escrow_effects USING(effect_id)"""):
            sources = {j for j, in db.execute(
                "SELECT source_job_id FROM escrow_sources WHERE artifact_id=?", (values[3],))}
            check({values[0], "DATA"} <= sources and len(sources) == 3, "changed exposure")
            origin, = sources - {values[0], "DATA"}
            observed[key] = (*values, origin)
        check(observed == expected and len(expected) == 6 - int(denied is not None),
              "changed effect identity or bytes")
    return len(observed)


def execute(path, trace, plan, pool, mode, small=False):
    spec, events = trace["spec"], trace["events"]
    start, stop, resume = (plan[k] for k in ("start", "stop", "resume"))
    i, name = plan["job"], spec["notice"]
    check(mode in MODES and plan["boundary"] in BOUNDARIES, "bad scenario")
    replay = Replay(path, spec, pool)
    order = list(range(len(events)))
    if mode != "original":
        order = order[:start] + order[stop:resume] + order[start:stop] + order[resume:]
    refused, discarded = None, False
    for n in order:
        event = events[n]
        kind, customer = event[:2]
        if n == 2:
            replay.publish("announce", name)
        if n == plan["revoke"]:
            replay.publish("revoke", name)
            replay.publish("settle", name)
        if n == stop and mode == "withdraw":
            replay.publish("revoke", "ABCDEF"[i])
        if n == start and mode != "original" and kind == "compute":
            result = replay.perform(["transfer", *event[1:4]], repeat=True)
            check(result == ("job_revoked" if mode == "withdraw" else "sent"),
                  "unexpected resume decision")
            if result != "sent":
                refused, discarded = "revalidate", True
        if discarded and customer == i and kind != "retire":
            continue
        value = replay.perform(event)
        if mode == "withdraw" and customer == i and n >= start and kind in ("observe", "commit"):
            check(value == ("job_revoked" if kind == "observe" else "source_revoked"),
                  "unexpected denial")
            refused, discarded = kind, True
        else:
            expected = len(_payload(customer, 1)) if small and kind == "compute" else event[4]
            check(value == expected, f"event {n} {kind}: {value} differs from {expected}")
    check(not replay.data and not replay.payload and (refused is not None) == (mode == "withdraw"),
          "incomplete suspension")
    count = inspect(path, spec, events, i if mode == "withdraw" else None, small)
    return dict(mode=mode, effects=count, refused=refused, calls=replay.calls)


def batch(path):
    path.mkdir()
    before = snapshot()
    pools, checks = {}, []
    for spec, row, ref, trace in inputs():
        result = analyze(spec, row, ref, trace)
        if not result["results"].get("boundary", {}).get("moves", {}).get("0"):
            continue
        order = schedule(trace, result)
        if spec["index"] not in pools:
            pools[spec["index"]] = intake(spec)[0]
        pool = pools[spec["index"]]
        case = path / spec["case"]
        case.mkdir()
        observations = [execute(case / (mode + ".sqlite"), trace, order, pool, mode)
                        for mode in MODES]
        checks.append(dict(case=spec["case"], plan=order, observations=observations))
    check(checks, "no checks")
    after = snapshot()
    save(path / "observations.json", dict(before=before, after=after, checks=checks))
    print(json.dumps(dict(cases=[c["case"] for c in checks], usage=summarize(before, after)),
                     sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    batch(parser.parse_args().directory)
