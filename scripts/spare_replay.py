"""Check the independent decision, ledger and measured caller trace for each case."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

from cohortguard.deadline import check
from cohortguard.resources import summarize
from .drain_inputs import TARGETS, compact
from .drain_replay import _load
from .eviction_replay import _same
from .spare_inputs import registry
from .spare_ledger import verify_ledger
from .spare_oracle import oracle
from .spare_screen import record

DIGEST = "15117d040c5bf505b2db330af42f562cfac6b99e5ef89f85ac4914bef048b532"
STAGES = ("arrival", "admit", "begin", "acquired", "executed", "committed", "closed", "released")


def verify_case(directory, spec, size=4096):
    jobs, profile, window = spec["jobs"], spec["profile"], spec["window"]
    model = record(spec["index"], jobs, profile, replay=True)
    v = model["decisions"][window][1][spec["rule"]]
    db = directory / "ledger.sqlite"
    attempts = verify_ledger(db, spec, v if v >= 0 else None, size)
    check(attempts == oracle(jobs, profile, spec["changes"], v)[-1], "attempts disagree")
    trace = _load(directory / "trace.json")
    check(_same(trace["spec"], spec) and _same(trace["size"], size)
          and trace["ledger_bytes"] == db.stat().st_size, "wrong identity or disk usage")
    events, txs = iter(trace["events"]), iter(trace["transactions"])
    previous = trace["start"]
    check(type(previous) is int and type(trace["cpu_ns"]) is int and trace["cpu_ns"] > 0,
          "invalid clock")
    costs, counts = Counter(), Counter()
    ticket = 0

    def take(stage, *expected, transactions=1):
        nonlocal previous, ticket
        event = next(events, None)
        check(event and _same(event[:-1], [stage, *expected]), f"wrong {stage}")
        end = event[-1]
        check(type(end) is int and previous <= end, "invalid timestamp")
        cursor = previous
        for _ in range(transactions):
            tx = next(txs, None)
            check(tx and _same(tx["ticket"], ticket) and tx["lane"] == "service", "wrong ticket")
            stamps = [cursor, *(tx[k] for k in STAGES), end]
            check(all(type(s) is int for s in stamps) and stamps == sorted(stamps)
                  and tx["arrival"] == tx["admit"], "invalid FIFO interval")
            ticket += 1
            cursor = tx["released"]
        costs[stage] += end - previous
        counts[stage] += 1
        previous = end

    aux = [job[0] for job in jobs]
    required = {aux.index(s) for s in "XY"} if profile == "required" else set()

    def capture(i, kind):
        start = previous
        take("start", i, kind)
        if kind == "original" and aux[i] and (i in required or v != -2):
            take("scan", aux[i], 1)
        take("scan", TARGETS[i], jobs[i][1])
        take("capture", i, kind, transactions=2)
        costs[kind] += previous - start
        counts[kind] += 1

    take("grants", transactions=8)
    take("pool", transactions=0)
    take("choose", v, transactions=0)
    for i in range(6):
        capture(i, "original")
    if v >= 0:
        capture(v, "spare")
    for change in spec["changes"]:
        take("revoke", change)
    for i, kind, reason in attempts:
        if kind == "retry":
            capture(i, kind)
        take("inspect", i, kind)
        take("attempt", i, kind, reason)
        counts[reason] += 1
        if reason == "source_revoked":
            counts["terminal" if i in required or TARGETS[i] in spec["changes"]
                   else "collateral"] += 1
            counts["spare_denied"] += int(kind == "spare")
            counts["required_denied"] += int(i in required and aux[i] in spec["changes"])
    check(next(events, None) is None and next(txs, None) is None
          and len(trace["events"]) == sum(counts[k] for k in (
              "grants", "pool", "choose", "start", "scan", "capture", "revoke", "inspect", "attempt"))
          and ticket == len(trace["transactions"]), "extra evidence")
    check(counts["capture"] <= 10 and counts["collateral"] == counts["retry"]
          and counts["committed"] + counts["terminal"] == 6, "unfinished report")
    costs["wall"] = previous - trace["start"]
    costs["cpu"] = trace["cpu_ns"]
    costs["preparation"] = costs["choose"] + costs["original"] + costs["spare"]
    return dict(case=spec["case"], rule=spec["rule"], variant=v, counts=counts, costs_ns=costs,
                ledger_bytes=trace["ledger_bytes"], window_ms=window,
                over_window=costs["spare"] + costs["choose"] > window * 1_000_000)


def verify(directory):
    cases = registry()
    check(sha256("".join(map(compact, cases)).encode()).hexdigest() == DIGEST, "registry changed")
    check({p.name for p in directory.iterdir()} ==
          {"before.json", "after.json", *(s["case"] for s in cases)}, "wrong batch contents")
    usage = summarize(_load(directory / "before.json"), _load(directory / "after.json"))
    check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64}
          and usage["cpu_delta_usec"] > 0 and not any(usage["memory_events_delta"].values()),
          "wrong limits or memory event")
    rows = [verify_case(directory / spec["case"], spec) for spec in cases]
    totals, costs = Counter(), Counter()
    for row in rows:
        totals.update(row["counts"])
        costs.update(row["costs_ns"])
    spares = [r["costs_ns"]["spare"] for r in rows if r["variant"] >= 0]
    return dict(cases=len(rows), resources=usage, counts=totals, costs_ns=costs, rows=rows,
                over_window=[r["case"] for r in rows if r["over_window"]],
                spare_ns=dict(min=min(spares), median=median(spares), max=max(spares)),
                ledger_bytes=sum(r["ledger_bytes"] for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(verify(parser.parse_args().directory), indent=2, sort_keys=True))
