"""Post hoc checks of route complexity and real preparation costs."""

from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent


def profile(rows):
    columns = defaultdict(list)
    for r in rows:
        costs = r["costs_ns"]
        columns["wall_" + r["rule"]].append(costs["wall"])
        columns["choose_" + r["rule"]].append(costs["choose"])
        columns["schedule"].append(costs["schedule"])
        for item in r["builds"]:
            name = item["route"] + str(item["mib"])
            columns["build_" + name].append(item["build_ns"])
            columns["scan_" + name].append(item["scan_ns"])
    return {k: dict(n=len(samples), median_ns=median(samples), min_ns=min(samples),
                    max_ns=max(samples)) for k, samples in columns.items()}


def describe():
    live = json.loads((ROOT / "replay.json").read_text())
    screen = [json.loads(x) for x in (ROOT / "screen.jsonl").read_text().splitlines()]
    histogram = defaultdict(Counter)
    contrasts = []
    for item in screen:
        for rule in ("count", "preserve"):
            routes, spare = item["plans"][rule]
            histogram[rule][f"{routes.count('D')} detail originals, {int(spare >= 0)} spares"] += 1
        if item["plans"]["count"] != item["plans"]["preserve"]:
            contrasts.append(item["index"])
    live_choices = Counter(r["rule"] for r in live["rows"]
                           if r["plan"] != ["VVVVVV", -1])
    by_event = defaultdict(Counter)
    for row in live["rows"]:
        name = "+".join(row["changes"]) or "unchanged"
        metric = by_event[name]
        metric.update(row["counts"])
        metric["offers"] += 6
        metric["authorized"] += row["allowed"].bit_count()
        metric["terminal"] += 6 - row["allowed"].bit_count()
    return dict(plan_histogram=histogram, contrast_indices=contrasts,
                changed_live_preparation=live_choices, effects_by_history=by_event,
                intervals=profile(live["rows"]))


if __name__ == "__main__":
    print(json.dumps(describe(), sort_keys=True, indent=2))
