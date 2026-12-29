"""Audit service intervals, queue views and the enforceable grant history."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from cohortguard.deadline import check
from cohortguard.temporal_audit import AuditError
from .calibrate_replay import _resources
from .drain_inputs import TARGETS, compact
from .drain_replay import _load
from .eviction_replay import _same
from .live_inputs import registry
from .live_ledger import verify_ledger
from .live_oracle import choose, schedule


DIGEST = "dc4d130cd8cea7ce4b2c505cb466cfb97e916e972bba8f3bd03cf42eca9d332b"


def _interval(start, end, lower, upper):
    check(type(start) is type(end) is int and lower <= start <= end <= upper, "invalid interval")


def _calls(calls, retry, lower, elapsed):
    expected = []
    for op, start, end, reason in calls:
        _interval(start, end, lower, elapsed)
        lower = end
    if retry:
        read = calls[1][3]
        check(read in ("allowed", "revoked"), "invalid read")
        expected = [("start", "ok"), ("read", read)]
        if read == "allowed":
            expected.extend([("scan", "ok"), ("capture", "captured")])
        expected.append(("retire", "ok"))
    store = None
    if not retry or read == "allowed":
        store = calls[len(expected)]
        check(store[3] in ("committed", "source_revoked"), "invalid store")
        expected.append(("store", store[3]))
        if store[3] == "source_revoked":
            expected.append(("record", "ok"))
    check(expected == [(op, reason) for op, a, b, reason in calls], "incorrect call sequence")
    return store


def credit(ack, deadline, origins, triggers):
    return ack <= deadline and all(ack < triggers[s] for s in origins if s in triggers)


def _score(spec, trace, size):
    jobs, rule = spec["jobs"], spec["rule"]
    due, promised = schedule(jobs)
    triggers = dict(spec["changes"])
    check(set(trace) == {"actions", "views", "refusals", "changes", "pool_bytes", "prepare_ns",
                         "elapsed_ns", "due", "promised", "init"}, "unexpected trace")
    check(_same(trace["due"], due) and _same(trace["promised"], sorted(promised)),
          "changed promises or deadlines")
    check(type(trace["pool_bytes"]) is int and trace["pool_bytes"] == size * 8192 and
          type(trace["prepare_ns"]) is int and trace["prepare_ns"] > 0, "bad preparation")
    elapsed = trace["elapsed_ns"]
    check(type(elapsed) is int and elapsed > 0, "missing service time")
    begin, last = trace["init"]
    _interval(begin, last, 0, elapsed)
    changes = trace["changes"]
    check(len(changes) == len(triggers) and all(c["published_ns"] <= elapsed for c in changes),
          "incomplete change history")
    protected = sorted(i for i in promised if credit(due[i], due[i], (TARGETS[i], jobs[i][0]), triggers))
    pending = dict.fromkeys(range(6), 0)
    actions = iter(trace["actions"])
    order, canceled, retried, recovered = [], [], [], []
    stored, strict, timely, refusals = [], [], [], []
    switches = label2 = crossed = read_denied = 0
    overlapping = set()
    previous = frozenset()
    for now, visible, end in trace["views"]:
        check(pending, "view after completion")
        _interval(now, end, last, elapsed)
        check(isinstance(visible, list), "invalid inbox")
        revoked = frozenset(visible)
        # A tied timestamp permits either lock order. Earlier views stay visible.
        known = [c["source"] for c in changes if c["published_ns"] < now]
        possible = [c["source"] for c in changes if c["published_ns"] <= now]
        check(visible == sorted(possible[:len(visible)]) and len(known) <= len(visible)
              and previous <= revoked, "invalid publication view")
        previous = revoked
        last = end
        for i in tuple(pending):
            if TARGETS[i] in revoked:
                del pending[i]
                canceled.append(i)
        if not pending:
            continue
        action = next(actions)
        check(set(action) == {"i", "retry", "calls"}, "unexpected action")
        i, retry = action["i"], action["retry"]
        check(type(i) is type(retry) is int and i in pending and retry == pending[i], "wrong attempt")
        decisions = {r: choose(r, jobs, pending, now, revoked) for r in sorted({"reserve", "priced", rule})}
        check(i == decisions[rule], "wrong dispatch")
        switches += decisions["reserve"] != decisions["priced"]
        pending.pop(i)
        target, aux = TARGETS[i], jobs[i][0]
        order.append(target.lower() if retry else target)
        if retry:
            retried.append(i)
        calls = action["calls"]
        store = _calls(calls, retry, end, elapsed)
        last = calls[-1][2]
        for op, start, stop, _ in calls:
            if op != "record":
                overlapping.update(c["source"] for c in changes
                                   if max(start, c["invoked_ns"]) < min(stop, c["returned_ns"]))
        if store is None:
            read_denied += 1
            continue
        _, start, ack, reason = store
        origins = (target,) if retry else (target, aux)
        crossed += any(start < triggers[s] <= ack for s in origins if s in triggers)
        if reason == "source_revoked":
            refusals.append([f"q{i}-{retry}", ack, reason])
            if not retry:
                pending[i] = 1
            continue
        stored.append(i)
        if retry:
            recovered.append(i)
        elif jobs[i][2] == 2:
            label2 += 1
        if ack <= due[i]:
            timely.append(i)
        if credit(ack, due[i], origins, triggers):
            strict.append(i)
    check(not pending and next(actions, False) is False and len(trace["views"]) <= len(order) + 1,
          "unfinished queue or extra observation")
    check(_same(refusals, trace["refusals"]), "wrong refusal log")
    check(all(TARGETS[i] in triggers for i in set(range(6)) - set(stored)),
          "authorized report missing")
    return dict(case=spec["case"], index=spec["index"], rule=rule, repeat=spec["repeat"],
                warmup=spec["warmup"], changes=spec["changes"], elapsed_ns=elapsed,
                order="".join(order), promised=sorted(promised), protected=protected,
                stored=sorted(stored), strict=sorted(strict), timely=sorted(timely),
                retried=sorted(retried), recovered=sorted(recovered), canceled=sorted(canceled),
                denied=len(refusals), read_denied=read_denied, choices=len(order),
                switches=switches, label2=label2, overlaps=len(overlapping), crossed=crossed,
                return_lag_ns=[c["returned_ns"] - c["scheduled_ns"] for c in changes],
                publish_lag_ns=[c["published_ns"] - c["scheduled_ns"] for c in changes])


def verify_case(path, spec, size=4096):
    try:
        trace = _load(Path(path) / "trace.json")
        row = _score(spec, trace, size)
        verify_ledger(path, spec, trace, size)
        return row
    except (OSError, TypeError, KeyError, ValueError, IndexError, StopIteration, OverflowError) as exc:
        raise AuditError(f"{spec['case']}: invalid case {exc}") from exc


def verify(directory, size=4096):
    directory = Path(directory)
    cases = registry()
    check(sha256("".join(map(compact, cases)).encode()).hexdigest() == DIGEST, "registry changed")
    manifest = _load(directory / "manifest.json")
    check(type(size) is int and size in (1, 4096) and _same(manifest["cases"], cases)
          and manifest["state_kib"] == size, "wrong manifest")
    clock = manifest["clock"]
    check(clock["monotonic"] is True and clock["adjustable"] is False and clock["resolution"] > 0,
          "wrong clock")
    check({p.name for p in directory.glob("case-*")} == {s["case"] for s in cases}
          and _same(_load(directory / "failures.json"), []), "incomplete run")
    if size == 4096:
        _resources(directory)
        check(_load(directory / "resources.json")["summary"]["memory_events_delta"]["max"] == 0,
              "memory limit event")
    return [verify_case(directory / spec["case"], spec, size) for spec in cases]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--rows", action="store_true")
    args = parser.parse_args()
    records = verify(args.directory)
    if args.rows:
        for record in records:
            print(compact(record), end="")
    else:
        from .live_stats import summarize

        print(json.dumps(summarize(records), indent=2, sort_keys=True))
