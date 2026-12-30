"""Reconstruct request schedules, source decisions and actual timely effects."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import sqlite3
from statistics import median

from cohortguard.deadline import check
from cohortguard.resources import summarize
from .drain_inputs import compact
from .drain_replay import _load
from .eviction_replay import _same
from .route_inputs import GRANTS, PRIMARY, registry
from .route_ledger import verify_ledger
from .route_oracle import choices, evaluate

DIGEST = "f3f75e3ebd32a81dc0e9c35c20841950306e2b2e39242570dbb69cf69bd6baee"
STAGES = ("arrival", "admit", "begin", "acquired", "executed", "committed", "closed", "released")


@lru_cache(maxsize=8)
def _plans(jobs):
    return choices(jobs)


def _authority_times(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT kind,data FROM authority_events ORDER BY sequence")
        return iter([(kind, json.loads(data)) for kind, data in rows])


def verify_case(directory, spec, small=False):
    trace, db = _load(directory / "trace.json"), directory / "ledger.sqlite"
    check(_same(trace["spec"], spec) and trace["small"] is small
          and trace["disk"] == db.stat().st_size, "wrong trace")
    jobs, changes, rule = spec["jobs"], spec["changes"], spec["rule"]
    plan = _plans(tuple(map(tuple, jobs)))[rule]
    routes, spare = plan
    previous, request, dispatch = (trace[k] for k in ("setup", "request", "dispatch"))
    check(all(type(t) is int and t > 0 for t in (previous, request, dispatch, trace["cpu_ns"]))
          and previous <= request <= dispatch, "bad clock")
    order, _, allowed, _, _ = evaluate(jobs, plan, changes, rule == "cheap", dispatch - request)
    attempts = verify_ledger(db, spec, plan, order, small)
    events, txs = iter(trace["events"]), iter(trace["transactions"])
    history = _authority_times(db)
    costs, counts = Counter(), Counter()
    ticket = marks = 0

    def take(stage, *fields, transactions=()):
        nonlocal previous, ticket, marks
        event = next(events, None)
        check(event and _same(event[:-1], [stage, *fields]), f"unexpected {stage} event")
        end = event[-1]
        check(type(end) is int and end >= previous, "timestamp regression")
        marks += 1
        cursor = previous
        for kind in transactions:
            tx = next(txs, None)
            check(tx and _same(tx["ticket"], ticket) and tx["lane"] == "service", "wrong ticket")
            span = [cursor, *(tx[key] for key in STAGES), end]
            check(all(type(t) is int for t in span) and span == sorted(span)
                  and tx["admit"] == tx["arrival"], "invalid transaction span")
            if kind is not None:
                actual, data = next(history, (None, None))
                check(actual == kind, "wrong mutation")
                if kind in ("read", "capture", "commit"):
                    t = data["captured_at" if kind == "capture" else "checked_at"]
                    check(tx["acquired"] <= t <= tx["executed"], "authority timestamp mismatch")
            cursor = tx["released"]
            ticket += 1
        costs[stage] += end - previous
        previous = end

    builds = []

    def capture(i, kind, route):
        start = previous
        take("start", i, kind, route, transactions=("start",))
        for source in ("ABCDEF"[i], "DATA", route + jobs[i][0]):
            take("read", source, transactions=("read",))
        before = previous
        take("compute", i, route)
        scan = previous - before
        take("capture", i, kind, route, transactions=("capture", "retire"))
        builds.append(dict(i=i, kind=kind, route=route, mib=1 if small else jobs[i][1],
                           scan_ns=scan, build_ns=previous - start))
        counts[kind] += 1

    take("grants", transactions=("register",) * len(GRANTS))
    check(previous <= request, "request precedes grants")
    previous = request
    take("choose", *plan)
    for i, route in enumerate(routes):
        capture(i, "original", route)
    if spare != -1:
        capture(spare, "spare", "D" if routes[spare] == "V" else "V")
    for name in changes:
        take("revoke", name, transactions=("revoke",))
    check(previous <= dispatch, "premature dispatch")
    take("schedule", order)
    check(previous >= dispatch, "invalid dispatch time")

    timely = committed = 0
    responses = []
    for i, kind, route, reason in attempts:
        if kind == "retry":
            capture(i, kind, route)
        take("validate", i, kind, route, transactions=(None,))
        success = reason == "committed"
        take("attempt", i, kind, route, reason, transactions=("commit" if success else None,))
        counts[reason] += 1
        if success:
            committed |= 1 << i
            counts["via_" + kind] += 1
            if previous - request <= jobs[i][2]:
                timely |= 1 << i
        responses.append([i, kind, route, reason, previous - request])
    check(committed == allowed and len(builds) <= 12 and counts["committed"] == allowed.bit_count(),
          "wrong delivery set or budget")
    check(ticket == len(trace["transactions"]) and marks == len(trace["events"])
          and next(history, None) is None, "unexpected trailing evidence")
    check(sum(costs.values()) - costs["grants"] == previous - request, "unaccounted elapsed time")
    costs["wall"] = previous - request
    costs["cpu"] = trace["cpu_ns"]
    return dict(case=spec["case"], index=spec["index"], block=spec["block"], rule=rule,
                changes=changes, plan=plan, order=order, allowed=allowed, timely=timely,
                costs_ns=costs, counts=counts, builds=builds, responses=responses, disk=trace["disk"])


def aggregate(rows):
    totals, timing = defaultdict(lambda: defaultdict(Counter)), defaultdict(list)
    baseline = {(r["index"], r["block"]): r["timely"] for r in rows if r["rule"] == "reactive"}
    for r in rows:
        rule, changes = r["rule"], tuple(r["changes"])
        group = "stress" if changes not in PRIMARY else ("single" if changes else "unchanged")
        if not changes:
            timing[r["index"], rule].append(r["costs_ns"]["wall"])
        base = baseline[r["index"], r["block"]]
        score = totals[group][rule]
        score["cases"] += 1
        score["authorized"] += r["allowed"].bit_count()
        score["timely"] += r["timely"].bit_count()
        score["gain"] += (r["timely"] & ~base).bit_count()
        score["loss"] += (base & ~r["timely"]).bit_count()
    deviations = []
    for series in timing.values():
        check(len(series) == 5, "missing unchanged repeats")
        mid = median(series)
        deviations.extend(Fraction(abs(value - mid), mid) for value in series)
    check(len(deviations) == 60, "missing timing groups")
    return totals, ceil(sorted(deviations)[53] * 1_000_000)


def verify(directory):
    specs = registry()
    check(sha256("".join(map(compact, specs)).encode()).hexdigest() == DIGEST, "changed registry")
    check({p.name for p in directory.iterdir()} ==
          {"before.json", "after.json", "ingestion.json", *(s["case"] for s in specs)},
          "wrong batch contents")
    ingestion = _load(directory / "ingestion.json")
    examples = {str(s["index"]): s for s in specs}
    check(ingestion.keys() == examples.keys(), "missing source pool")
    retained = setup = 0
    for index, rows in ingestion.items():
        check(len(rows) == 6, "missing input")
        for i, row in enumerate(rows):
            n = examples[index]["jobs"][i][1] * 1048576
            expected = [n, n // 256 * (31806 + 5 * i)]
            check(row["target"] == "ABCDEF"[i] and row["bytes"] == n
                  and row["partitions"] == n // 65536 and _same(row["answers"], [expected] * 2),
                  "invalid preflight")
            retained += n
            for stage in ("load_ns", "certify_ns", "compare_ns"):
                check(type(row[stage]) is int and row[stage] > 0, "missing preflight cost")
                setup += row[stage]
    usage = summarize(_load(directory / "before.json"), _load(directory / "after.json"))
    check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64}
          and usage["cpu_delta_usec"] > 0 and not any(usage["memory_events_delta"].values())
          and usage["memory_peak_bytes"] >= retained, "unexpected resource usage")
    records = [verify_case(directory / s["case"], s) for s in specs]
    totals, p90 = aggregate(records)
    counts, costs = Counter(), Counter()
    for row in records:
        counts.update(row["counts"])
        costs.update(row["costs_ns"])
    return dict(totals=totals, p90_ppm=p90, repeatable=p90 <= 60_000, counts=counts,
                costs_ns=costs, ingestion_ns=setup, retained_bytes=retained, resources=usage,
                ledger_bytes=sum(row["disk"] for row in records), rows=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(verify(parser.parse_args().directory), indent=2, sort_keys=True))
