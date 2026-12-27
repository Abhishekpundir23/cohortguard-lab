"""Replay a frozen wall-clock comparison and export paired, descriptive tables."""

import argparse
from collections import Counter, defaultdict
import csv
from itertools import combinations
import json
from pathlib import Path

from cohortguard.baseline_cases import frozen_matrix
from cohortguard.deadline import check
from cohortguard.wall_clock import POLICIES
from .baseline_batch import batch


def blocks():
    """Group by the actual workload, independently of the rotated execution order."""
    grouped = defaultdict(dict)
    for index, case in enumerate(frozen_matrix()):
        plan = case["plan"]
        order = "".join(o["source"] for o in plan["offers"])
        profile = "".join(c["source"] for c in plan["changes"]) or "none"
        key = case["repeat"], case["engine"], order, profile
        check(case["policy"] not in grouped[key], "duplicate policy")
        grouped[key][case["policy"]] = (f"matrix-{index:03}", plan)
    check(len(grouped) == 36, "unexpected number of blocks")
    for (repeat, engine, order, profile), arms in grouped.items():
        check(arms.keys() == set(POLICIES), "unbalanced block")
        check(all(plan == arms["reactive"][1] for _, plan in arms.values()), "different plans")
        yield dict(repeat=repeat, engine=engine, order=order, profile=profile), arms


def pair(block, arms):
    """One signed difference per unordered comparison. Never fill absent cases."""
    for left, right in combinations(POLICIES, 2):
        a, b = arms[left], arms[right]
        row = dict(block, left=left, right=right, left_case=a["case"], right_case=b["case"],
                   left_status=a["status"], right_status=b["status"])
        for outcome in ("credited", "confirmed"):
            x, y = a[outcome], b[outcome]
            row["left_" + outcome] = x
            row["right_" + outcome] = y
            row[outcome + "_delta"] = None if x is None or y is None else x - y
        yield row


def _measured(directory, name, plan, row, label):
    data = directory / name / "data"
    raw = json.loads((data / "observations.json").read_bytes())
    result = json.loads((data / "results.json").read_bytes())
    check(all(row[k] == v for k, v in result["summary"].items()), "different case summary")
    resources = result["resources"]
    costs = result["serial_cost_ns"]
    counts = result["operation_counts"]
    decisions = {d["task_id"]: d for d in raw["decisions"]}
    offers = []
    for recipe, arrival, score in zip(plan["offers"], raw["arrivals"], result["offers"], strict=True):
        task = recipe["task_id"]
        decision = decisions[task]
        check(score["task_id"] == arrival["task_id"] == task
              and score["source"] == recipe["source"], "wrong offer binding")
        attempts = decision["attempts"]
        repair = attempts[1]["steps"] if score["repaired"] else []
        denied_ns = attempts[0]["steps"][-1]["end_ns"] if repair else None
        repair_ns = repair[-1]["end_ns"] - repair[0]["begin_ns"] if repair else None
        offers.append(dict(label, task=task, source=recipe["source"], arrival_ns=recipe["arrival"],
                           deadline_ns=recipe["deadline"], disposition=score["disposition"],
                           timing=score["timing"], confirmed=int(score["confirmed"]),
                           credited=int(score["credited"]), repaired=int(score["repaired"]),
                           denial_ns=denied_ns, repair_ns=repair_ns, ack_ns=score.get("ack_ns"),
                           first_trigger_ns=score.get("first_trigger_ns"), relation=score.get("relation"),
                           origins="".join(score.get("origins", [])), sequence=score.get("sequence"),
                           dispatch_lag_ns=arrival["dispatched_ns"] - recipe["arrival"],
                           view_ns=decision["view_ns"], policy_ns=decision["selected_ns"] - decision["view_ns"],
                           action=decision["action"], visible=decision["visible"]))
    check(sum(o["policy_ns"] for o in offers) == costs["policy"], "wrong selection costs")
    for field in ("confirmed", "credited"):
        check(sum(o[field] for o in offers) == row[field], "wrong outcome total")
    case = dict(label, offered=row["offered"], admitted=row["admitted"], stored=row["stored"],
                confirmed=row["confirmed"], credited=row["credited"], repairs=row["repairs"],
                events=result["audit"]["events"], setup_ns=raw["setup_ns"],
                service_ns=raw["shutdown_end_ns"], shutdown_ns=raw["shutdown_end_ns"] - raw["shutdown_begin_ns"],
                cpu_total_usec=resources["cpu_total_usec"], cpu_delta_usec=resources["cpu_delta_usec"],
                throttled_usec=resources["cpu_stat_delta"].get("throttled_usec"),
                memory_peak_bytes=resources["memory_peak_bytes"], pids_peak=resources["pids_peak"],
                memory_max_events=resources["memory_events_delta"]["max"])
    for operation in ("policy", "create", "start", "retire", "reset", "read", "scan", "capture", "commit"):
        case[operation + "_ns"] = costs.get(operation, 0)
        if operation != "policy":
            case[operation + "_count"] = counts.get(operation, 0)
    changes = [dict(label, **event) for event in result["changes"].values()]
    return case, offers, changes


def records(directory, summary):
    check(summary["mode"] == "matrix" and summary["planned"] == 108, "wrong experiment")
    rows = {row["case"]: row for row in summary["cases"]}
    check(len(rows) == len(summary["cases"]), "duplicate result")
    cases, offers, changes, pairs = [], [], [], []
    for block, registry in blocks():
        arms = {}
        for policy, (name, plan) in registry.items():
            row = rows.pop(name, None)
            status = "missing" if row is None else row["status"]
            label = dict(block, policy=policy, case=name, status=status)
            if status == "ok":
                case, tasks, events = _measured(directory, name, plan, row, label)
                offers.extend(tasks)
                changes.extend(events)
            else:
                if row is not None:
                    check(status == "failed" and row["credited"] == 0
                          and row["offered"] == len(plan["offers"]), "invalid failure")
                credit = 0 if row is not None else None
                case = dict(label, offered=len(plan["offers"]), credited=credit, confirmed=None,
                            reason=row["reason"] if row else "no result")
                for task in plan["offers"]:
                    offers.append(dict(label, task=task["task_id"], source=task["source"],
                                       timing=status, credited=credit, confirmed=None))
            arms[policy] = case
            cases.append(case)
        pairs.extend(pair(block, arms))
    check(not rows, "unknown result")
    return cases, offers, changes, pairs


def groups(rows, keys):
    index = defaultdict(list)
    for row in rows:
        index[tuple(row[key] for key in keys)].append(row)
    for values, subset in index.items():
        yield dict(zip(keys, values)), subset


def totals(offers):
    counts = Counter(o["timing"] for o in offers)
    repaired = [o for o in offers if o.get("repaired")]
    stored = [o for o in offers if o.get("disposition") == "stored"]
    return dict(offered=len(offers), admitted=len(offers) - counts["failed"] - counts["missing"],
                stored=len(stored), confirmed=sum(o["confirmed"] or 0 for o in offers),
                credited=sum(o["credited"] or 0 for o in offers),
                repairs=len(repaired), repairs_stored=sum(o["disposition"] == "stored" for o in repaired),
                repairs_confirmed=sum(o["confirmed"] for o in repaired),
                repairs_credited=sum(o["credited"] for o in repaired),
                **{k: counts[k] for k in ("on_time", "late", "unknown", "missed", "canceled",
                                         "withdrawn_before_arrival", "uncertain", "failed", "missing")},
                **{k: sum(o["relation"] == k for o in stored)
                   for k in ("unresolved_at_trigger", "started_at_or_after_trigger")})


def compare(pairs):
    deltas = [p["credited_delta"] for p in pairs if p["credited_delta"] is not None]
    return dict(blocks=len(pairs), unpaired=len(pairs) - len(deltas),
                with_failure=sum("failed" in (p["left_status"], p["right_status"]) for p in pairs),
                wins=sum(d > 0 for d in deltas), ties=deltas.count(0), losses=sum(d < 0 for d in deltas),
                paired_delta=sum(deltas) if deltas else None)


def tables(directory):
    # Replay all ledgers, outputs, costs and the saved summary before aggregating.
    summary = batch(directory)
    cases, offers, changes, pairs = records(directory, summary)
    outcomes, comparisons = [], []
    for split in ((), ("engine",), ("order",), ("profile",), ("engine", "order", "profile")):
        for key, selected in groups(offers, ("policy",) + split):
            outcomes.append(dict(key, **totals(selected)))
        for key, selected in groups(pairs, ("left", "right") + split):
            comparisons.append(dict(key, **compare(selected)))
    sources = [dict(key, **totals(selected)) for key, selected in groups(offers, ("policy", "source"))]
    return dict(cases=cases, offers=offers, changes=changes, pairs=pairs, outcomes=outcomes,
                comparisons=comparisons, sources=sources)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="existing matrix batch")
    parser.add_argument("output", type=Path, help="fresh directory for CSV files")
    args = parser.parse_args(argv)
    results = tables(args.directory)
    args.output.mkdir(parents=True, exist_ok=False)
    for name, rows in results.items():
        fields = list(dict.fromkeys(key for row in rows for key in row))
        with (args.output / (name + ".csv")).open("x", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    return int(any(row["status"] != "ok" for row in results["cases"]))


if __name__ == "__main__":
    raise SystemExit(main())
