"""Score fixed-price plans independently of process timing and authority."""

import argparse
from collections import Counter
import json
from pathlib import Path

from cohortguard.deadline import check
from .drain_inputs import compact
from .pending_inputs import RULES
from .pending_oracle import oracle
from .pending_policy import DISPATCH, MS, OPEN, RETIRE, cost, plan, route_for, suffix
from .route_inputs import development


def model(jobs, notice, rule, order, withdrawn, settlement):
    cancel = rule == "cancel"
    clock = DISPATCH + (RETIRE if cancel else 0)
    finish = {}
    for i in order:
        if clock >= settlement:
            break
        clock += cost(jobs, i, route_for(jobs, i))
        finish[i] = OPEN + clock
    clock = max(clock, settlement)
    for i, duration, reply in suffix(jobs, notice, withdrawn, cancel):
        if i not in finish:
            clock += duration
            if reply:
                finish[i] = OPEN + clock
    return sum(1 << i for i, time in finish.items() if time <= jobs[i][2])


def compare(hits, totals, pairs):
    for rule, hit in hits.items():
        totals[rule].update(timely=hit.bit_count(), gain=(hit & ~hits["wait"]).bit_count(),
                            loss=(hits["wait"] & ~hit).bit_count())
        for other, base in hits.items():
            if other != rule:
                pairs[rule][other].update(gain=(hit & ~base).bit_count(),
                                          loss=(base & ~hit).bit_count())


def counters():
    return ({rule: Counter() for rule in RULES},
            {r: {s: Counter() for s in RULES if r != s} for r in RULES})


def screen(stream):
    totals, pairs = counters()
    different, witnesses = Counter(), {}
    count = 0
    for index, jobs in enumerate(development()):
        for notice in ("A", "V" + jobs[0][0]):
            plans = {rule: plan(jobs, notice, rule) for rule in RULES}
            check(oracle(jobs, notice) == plans, f"oracle mismatch {index} {notice}")
            count += 1
            for rule in RULES:
                different[rule] += plans[rule] != plans["guard"]
            for withdrawn in (False, True):
                series = {rule: [] for rule in RULES}
                for ms in range(0, 221, 2):
                    hits = {r: model(jobs, notice, r, order, withdrawn, ms * MS)
                            for r, order in plans.items()}
                    compare(hits, totals, pairs)
                    for rule, hit in hits.items():
                        series[rule].append(hit)
                        totals[rule].update(cases=1, authorized=6 - int(withdrawn and notice == "A"))
                        for kind, mask in (("gain", hit & ~hits["wait"]),
                                           ("loss", hits["wait"] & ~hit)):
                            if mask:
                                witnesses.setdefault(f"{rule}_{kind}", dict(
                                    index=index, notice=notice, withdrawn=withdrawn, ms=ms,
                                    plans=plans, hits=hits, customers=mask))
                stream.write(compact(dict(index=index, notice=notice, withdrawn=withdrawn,
                                          jobs=jobs, plans=plans, hits=series)))
    return dict(oracle_matches=count, different_from_guard=different, totals=totals,
                pairwise=pairs, witnesses=witnesses)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=Path, required=True)
    with parser.parse_args().rows.open("x") as stream:
        print(json.dumps(screen(stream), sort_keys=True, indent=2))
