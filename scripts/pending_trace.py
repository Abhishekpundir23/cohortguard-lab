"""Replay the service and publisher independently, then merge writer tickets."""

from collections import deque
from functools import lru_cache

from cohortguard.deadline import check
from .drain_replay import _load
from .eviction_replay import _same
from .pending_ledger import verify_ledger
from .pending_oracle import oracle
from .route_ledger import _payload
from .route_replay import STAGES


@lru_cache(maxsize=16)
def _plans(jobs, notice):
    return oracle(jobs, notice)


def _ordered(*times):
    check(all(type(t) is int and t > 0 for t in times) and list(times) == sorted(times),
          "invalid event clock")


def _publisher(trace, spec):
    events = trace["publisher"]
    notice, delayed = spec["notice"], spec["scenario"] == "delayed"
    expected = ["notice", "revoke"] if spec["changes"] else ["notice"]
    if delayed:
        expected.reverse()
    expected.append("settle" if spec["changes"] else "abort")
    check(_same([e[:-2] for e in events], [[kind, 1, notice] for kind in expected]),
          "wrong publication history")
    observe, transfer = trace["events"][1:3]
    _ordered(observe[-1], *events[0][-2:], transfer[-2])
    _ordered(transfer[-1], trace["origin"], trace["origin"] + spec["delay_ns"],
             *(t for e in events[1:] for t in e[-2:]), trace["settled"], trace["end"])


def _service(trace, spec, small):
    jobs, notice, rule = spec["jobs"], spec["notice"], spec["rule"]
    order = sorted(range(1, 6), key=lambda i: (jobs[i][2], i))
    revoked = set(spec["changes"])
    calls = iter(trace["events"])
    cursor = trace["request"]

    def take(kind, result, i=0, epoch=1, route="V"):
        nonlocal cursor
        event = next(calls, None)
        check(event and _same(event[:-2], [kind, i, epoch, route, result]),
              f"expected {kind} {result} for report {i} epoch {epoch}")
        _ordered(cursor, *event[-2:], trace["end"])
        cursor = event[-1]

    def deliver(i, epoch, route):
        size = 1 if small else jobs[i][1]
        take("compute", len(_payload(i, size)), i, epoch, route)
        take("capture", "captured", i, epoch, route)
        take("retire", "worker_retired", i, epoch, route)
        take("commit", "committed", i, epoch, route)

    def serve(i, epoch=1):
        route = "V" if jobs[i][0] == jobs[0][0] else "D"
        if epoch == 2 and route + jobs[i][0] in revoked:
            route = "D"
        take("start", "started", i, epoch, route)
        if route + jobs[i][0] in revoked:
            check(epoch == 1 and i != 0, "unavailable retry")
            take("observe", "job_revoked", i, epoch, route)
            take("retire", "worker_retired", i, epoch, route)
            serve(i, 2)
            return
        take("observe", "read_recorded", i, epoch, route)
        take("transfer", "sent", i, epoch, route)
        deliver(i, epoch, route)

    take("start", "started")
    take("observe", "read_recorded")
    first = ("job_revoked" if spec["scenario"] == "delayed" else
             "sent" if notice not in ("A", "V" + jobs[0][0]) else
             "cancel" if rule == "cancel" else "park")
    take("transfer", first)
    begin, finish = trace["decision"]
    _ordered(cursor, trace["origin"], begin, finish, trace["end"])
    cursor = finish
    plan = (_plans(tuple(map(tuple, jobs)), notice)[rule]
            if first in ("park", "cancel") else [])
    check(_same(trace["plan"], plan), "decision differs from exhaustive oracle")
    if first == "cancel":
        take("retire", "worker_retired")

    # A settlement during a nonpreemptive report stops the *next* launch.
    launches, done = iter(trace["launches"]), set()
    for i in plan:
        sample = next(launches, None)
        check(sample and len(sample) == 3 and _same(sample[0], i), "missing or wrong launch")
        _, stamp, stopped = sample
        _ordered(cursor, stamp, trace["end"])
        cursor = stamp
        check(stopped is (stamp >= trace["settled"]), "invalid settlement sample")
        if stopped:
            break
        route = "V" if jobs[i][0] == jobs[0][0] else "D"
        check(notice not in ("ABCDEF"[i], "DATA", route + jobs[i][0]), "dependent launch")
        serve(i)
        done.add(i)
    check(not list(launches), "extra launch")

    if first != "sent":
        cursor = max(cursor, trace["settled"])
    if first == "park":
        take("transfer", "job_revoked" if revoked else "sent")
    if first == "sent" or (first == "park" and not revoked):
        deliver(0, 1, "V")
    else:
        if first != "cancel":
            take("retire", "worker_retired")
        if "A" not in revoked:
            serve(0, 2)
    for i in order:
        if i not in done:
            serve(i)
    check(not list(calls), "extra service event")


def _actions(trace):
    # Calls from the two threads can overlap. Only admission order binds the
    # ledger, while each thread still has a strictly serial call sequence.
    service = deque([["register", trace["setup"], trace["request"]]] * 11)
    service.extend(e for e in trace["events"] if e[0] != "compute")
    grants = deque(e for e in trace["publisher"] if e[0] == "revoke")
    checks = deque(trace["checks"])
    actions = []
    arrival = released = trace["setup"]
    for ticket, tx in enumerate(trace["transactions"]):
        lane = tx["lane"]
        check(_same(tx["ticket"], ticket) and lane in ("service", "grant"), "wrong writer ticket")
        queue = grants if lane == "grant" else service
        check(queue, "unexpected transaction")
        event = queue.popleft()
        _ordered(event[-2], *(tx[k] for k in STAGES), event[-1])
        check(arrival <= tx["arrival"] and tx["admit"] == max(released, tx["arrival"]),
              "writer violated FIFO")
        arrival, released = tx["arrival"], tx["released"]
        kind = event[0]
        if kind == "register":
            continue
        interval = [tx["acquired"], tx["executed"]]
        if kind == "revoke":
            actions.append([kind, event[2], *interval])
        elif kind == "transfer":
            check(checks, "missing handoff check")
            stamp, sample, active = checks.popleft()
            result = event[4]
            check(_same(active, [1] if result in ("park", "cancel") else []), "notice mismatch")
            if result == "job_revoked":
                check(stamp is None and sample is None, "revoked grant passed check")
            else:
                check(type(stamp) is int and type(sample) is float and
                      tx["acquired"] <= stamp <= sample <= tx["executed"], "handoff clock")
        elif kind != "observe" or event[4] == "read_recorded":
            actions.append([*event[:4], *interval])
    check(not service and not grants and not checks, "unmatched transactions or checks")
    return actions


def verify_case(path, spec, small=False):
    check({p.name for p in path.iterdir()} == {"ledger.sqlite", "trace.json"}, "wrong case files")
    trace, db = _load(path / "trace.json"), path / "ledger.sqlite"
    check(_same(trace["spec"], spec) and trace["small"] is small
          and _same(trace["disk"], db.stat().st_size), "case or disk mismatch")
    _ordered(trace["setup"], trace["request"], trace["end"])
    _ordered(trace["cpu_ns"])
    _service(trace, spec, small)
    _publisher(trace, spec)
    return trace, verify_ledger(db, spec, _actions(trace), small)
