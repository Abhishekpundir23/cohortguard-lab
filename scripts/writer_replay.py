"""Independently check each service history before reconstructing writer costs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from cohortguard.deadline import check
from .calibrate_replay import _resources
from .drain_inputs import compact
from .drain_replay import _load
from .eviction_replay import _same
from .live_replay import verify_case as verify_live
from .writer_audit import audit
from .writer_inputs import registry


DIGEST = "f1ca1246a77d48b39f8bb48c57a1ae016fa7b512319793c382b8b9f8f22ff8b2"


def _interval(tx, start, end):
    return dict(entry=tx["arrival"] - start, queue=tx["admit"] - tx["arrival"],
                setup=tx["begin"] - tx["admit"], acquire=tx["acquired"] - tx["begin"],
                execute=tx["executed"] - tx["acquired"], commit=tx["committed"] - tx["executed"],
                close=tx["closed"] - tx["committed"], exit=end - tx["closed"],
                total=end - start)


def _handoffs(txs):
    """Reconstruct each contested handoff without using the gate implementation."""
    for i, owner in enumerate(txs):
        # Arrival and release are serialized by the gate lock. Equal clock
        # readings can mean immediate admission or a zero-duration wait.
        waiting = [other for other in txs[i+1:] if other["arrival"] < owner["released"]]
        check(len(waiting) <= 1, "multiple waiting writers")
        if waiting:
            priority = min(waiting, key=lambda t: (t["lane"] != "grant", t["ticket"]))
            check(priority["ticket"] == i + 1 and priority["admit"] == owner["released"],
                  "handoff differs from grant priority")


def verify_case(path, spec, size=4096):
    row = verify_live(path, spec, size)
    trace = _load(path / "trace.json")
    txs = _load(path / "writers.json")
    audit(path, spec, trace, txs)
    if spec["mode"] == "fifo":
        _handoffs(txs)
    service = [t for t in txs if t["lane"] == "service"]
    grants = [t for t in txs if t["lane"] == "grant"]
    calls = [(op, a, b) for action in trace["actions"] for op, a, b, _ in action["calls"]
             if op not in ("scan", "record")]
    last_store = max(b for op, _, b in calls if op == "store")
    observed = set(trace["views"][-1][1])
    changes = trace["changes"]
    row.update(mode=spec["mode"], unseen=sum(c["source"] not in observed for c in changes),
               after_last=sum(c["published_ns"] > last_store for c in changes),
               service=[_interval(tx, a, b) for tx, (_, a, b) in zip(service, calls, strict=True)],
               grant=[])
    for tx, change in zip(grants, changes, strict=True):
        start, end = change["invoked_ns"], change["returned_ns"]
        durations = _interval(tx, start, end)
        durations.update(dispatch=start - change["scheduled_ns"], notify=change["published_ns"] - end,
                         total=change["published_ns"] - change["scheduled_ns"],
                         passed=sum(s["ticket"] > tx["ticket"] and s["acquired"] < tx["acquired"]
                                    for s in service))
        row["grant"].append(durations)
    return row


def verify(directory, size=4096):
    directory = Path(directory)
    cases = registry()
    check(sha256("".join(map(compact, cases)).encode()).hexdigest() == DIGEST, "registry changed")
    manifest = _load(directory / "manifest.json")
    check(type(size) is int and size in (1, 4096) and _same(manifest["cases"], cases)
          and _same(manifest["state_kib"], size), "wrong manifest")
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
        from .writer_stats import summarize

        print(json.dumps(summarize(records), indent=2, sort_keys=True))
