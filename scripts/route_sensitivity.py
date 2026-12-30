"""Post hoc diagnostic on verified rows. No change to the frozen results."""

from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

from cohortguard.deadline import check
from .route_oracle import evaluate


def compare(records, planning_ns):
    """Limit initial alternatives to a single detail, then price planner time alone."""
    restricted = [("VVVVVV", -1)] + [("V" * i + "D" + "V" * (5 - i), -1) for i in range(6)]
    summary = defaultdict(Counter)
    differing = []
    for rec in records:
        jobs = rec["jobs"]
        primary = rec["histories"][:5]
        options = []
        for plan in restricted:
            evaluations = [evaluate(jobs, plan, history["changes"]) for history in primary]
            if all(not (history["outputs"]["reactive"][1] & ~result[1])
                   for history, result in zip(primary, evaluations, strict=True)):
                options.append((-sum(row[1].bit_count() for row in evaluations),
                                evaluations[0][3], plan))
        limited = min(options)[-1]
        full = tuple(rec["plans"]["preserve"])
        if limited != full:
            differing.append(rec["index"])
        for position, history in enumerate(rec["histories"]):
            group = "primary" if position < 5 else "stress"
            changes = history["changes"]
            baseline = history["outputs"]["reactive"][1]
            for name, plan, overhead in (("limited", limited, 0), ("full", full, 0),
                                         ("full_with_selection_time", full, planning_ns)):
                prep = evaluate(jobs, plan, changes)[3]
                start = prep + 5_000_000 * len(changes) + overhead
                hits = evaluate(jobs, plan, changes, elapsed=start)[1]
                if name == "full":
                    check(hits == history["outputs"]["preserve"][1], "replay disagreement")
                summary[group + "_" + name].update(timely=hits.bit_count(),
                                                    gain=(hits & ~baseline).bit_count(),
                                                    loss=(baseline & ~hits).bit_count())
    return dict(results=summary, differing=differing, median_selection_ns=planning_ns)


def deviation(rows):
    """Attribute wall deviation to independent stage deltas on unchanged requests."""
    groups = defaultdict(list)
    for row in rows:
        if not row["changes"]:
            groups[row["index"], row["rule"]].append(row)
    exceptions = []
    for series in groups.values():
        check(len(series) == 5, "missing repeats")
        typical = median(item["costs_ns"]["wall"] for item in series)
        for row in series:
            costs = row["costs_ns"]
            delta = costs["wall"] - typical
            if abs(delta) * 100 > 6 * typical:
                changes = {name: costs[name] - median(item["costs_ns"][name] for item in series)
                           for name in ("read", "start", "capture", "compute", "validate",
                                        "attempt", "choose", "schedule")}
                exceptions.append(dict(case=row["case"], rule=row["rule"], delta_ns=delta,
                                       stage_delta_ns=changes, median_ns=typical))
    return exceptions


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "evidence" / "routes"
    rows = json.loads((root / "replay.json").read_text())["rows"]
    records = [json.loads(line) for line in (root / "screen.jsonl").read_text().splitlines()]
    planning = median(r["costs_ns"]["choose"] for r in rows if r["rule"] == "preserve")
    data = compare(records, round(planning))
    data["unchanged_over_six_percent"] = deviation(rows)
    print(json.dumps(data, indent=2, sort_keys=True))
