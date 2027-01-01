"""Run separate source-price calibration, probe and comparison phases."""

import argparse
import json
from pathlib import Path
from time import monotonic_ns, process_time_ns

from cohortguard.deadline import check
from cohortguard.resources import snapshot, summarize
from .placement_fixture import save
from .priced_inputs import CALIBRATION, PROBE_BUDGET, RULES, WITNESSES, registry
from .priced_policy import choose, dispatch, work
from .route_fixture import Broker, intake
from .route_policy import OTHER, VIEWS, service


def execute(directory, spec, pool, config=None, small=False):
    directory.mkdir()
    path = directory / "ledger.sqlite"
    jobs, rule = spec["jobs"], spec["rule"]
    check(len(pool) == len(jobs) == 6 and all(
        s.target == "ABCDEF"[i] and len(s.detail) == (1 if small else jobs[i][1]) * 1048576
        for i, s in enumerate(pool)), "pool mismatch")
    setup = monotonic_ns()
    broker = Broker(path, jobs, pool)
    # Grants are complete before the request clock starts.
    cpu = process_time_ns()
    request = monotonic_ns()
    if config is None:
        proposed = {"views": VIEWS, "split": ("DVDVDV", -1)}[rule]
    elif rule == "fixed":
        proposed = WITNESSES[spec["index"]], -1
    else:
        proposed = choose(jobs, rule, config["profiles"], config["budget"])
    decision_end = monotonic_ns()
    over = rule == "guard" and decision_end - request > config["budget"]
    plan = VIEWS if over else proposed
    broker.mark("choose", *plan)
    routes, spare = plan
    for i, route in enumerate(routes):
        broker.capture(i, "original", route)
    if spare >= 0:
        broker.capture(spare, "spare", OTHER[routes[spare]])
    broker.publish(spec["changes"])
    dispatch_at = monotonic_ns()
    if config is None:
        order = service(jobs, plan, broker.revoked, dispatch_at - request)[0]
    else:
        costs = work(jobs, plan, broker.revoked, config["profiles"][1])
        order = dispatch(jobs, costs, dispatch_at - request)[0]
    broker.mark("schedule", order)
    for i in order:
        broker.deliver(i, plan)
    cpu_ns = process_time_ns() - cpu
    save(directory / "trace.json", dict(spec=spec, small=small, setup=setup, request=request,
                                       proposed=proposed, decision_end=decision_end,
                                       dispatch=dispatch_at, cpu_ns=cpu_ns, events=broker.events,
                                       transactions=broker.gate.transactions, disk=path.stat().st_size))


def batch(directory, config):
    directory.mkdir(parents=True)
    before = snapshot()
    save(directory / "before.json", before)
    save(directory / "prices.json", config)
    examples = {}
    pool = None
    for spec in registry(pilot=config is None):
        index = str(spec["index"])
        if index not in examples:
            pool = None
            pool, examples[index] = intake(spec)
        execute(directory / spec["case"], spec, pool, config)
        print(spec["case"], flush=True)
    save(directory / "ingestion.json", examples)
    after = snapshot()
    save(directory / "after.json", after)
    print(json.dumps(summarize(before, after), sort_keys=True))


def probes(profiles):
    queues = {s["index"]: s["jobs"] for s in registry(pilot=True)}
    rows = []
    rules = RULES[:-1]
    for turn in range(15):
        for index in CALIBRATION:
            start = (turn + index) % len(rules)
            for rule in rules[start:] + rules[:start]:
                jobs = queues[index]
                begin = monotonic_ns()
                plan = choose(jobs, rule, profiles, PROBE_BUDGET)
                end = monotonic_ns()
                rows.append(dict(turn=turn, index=index, rule=rule, plan=plan, ns=end - begin))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pilot", action="store_true")
    mode.add_argument("--probe", type=Path)
    mode.add_argument("--prices", type=Path)
    args = parser.parse_args()
    if args.probe:
        save(args.directory, probes(json.loads(args.probe.read_text())["profiles"]))
    else:
        batch(args.directory, None if args.pilot else json.loads(args.prices.read_text()))
