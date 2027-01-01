"""Split large request deviations into SQLite stages using paired middle runs."""

from collections import Counter, defaultdict, deque
import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
FIELDS = ("arrival", "admit", "begin", "acquired", "executed", "committed", "closed", "released")
COUNTS = dict(start=1, capture=2, revoke=1, validate=1, attempt=1)


def split(trace):
    # The broker completes eleven initial grants before the request clock.
    tickets = deque(trace["transactions"][11:])
    start = trace["request"]
    stages = defaultdict(Counter)
    for event in trace["events"][1:]:
        name, end = event[0], event[-1]
        stages[name]["outside"] += end - start
        count = COUNTS.get(name, 0)
        if name == "reads":
            count = 1 if trace["spec"]["rule"] == "atomic" else 3
        for _ in range(count):
            tx = tickets.popleft()
            if not start <= tx["arrival"] <= tx["released"] <= end:
                raise ValueError("unmatched transaction interval")
            stages[name]["outside"] -= tx["released"] - tx["arrival"]
            for left, right in zip(FIELDS, FIELDS[1:]):
                stages[name][right] += tx[right] - tx[left]
        start = end
    if tickets or sum(sum(v.values()) for v in stages.values()) != start - trace["request"]:
        raise ValueError("wall accounting mismatch")
    return stages


def analyze():
    outliers = json.loads((ROOT / "replay.json").read_text())["outliers"]
    by_stage, group_counts, largest_cases = defaultdict(Counter), defaultdict(Counter), []
    with ZipFile(ROOT / "raw.zip") as archive:
        def load(case):
            return split(json.loads(archive.read("run-001/" + case + "/trace.json")))

        for item in outliers:
            name, group = item["largest"], item["group"] + "-" + item["rule"]
            sample = load(item["case"])[name]
            a, b = [load(case)[name] for case in item["reference"]]
            delta = {key: 2 * sample[key] - a[key] - b[key] for key in sample}
            if sum(delta.values()) != item["twice_delta_ns"][name]:
                raise ValueError("stage accounting mismatch")
            component = max(delta, key=lambda k: abs(delta[k]))
            by_stage[name][component] += 1
            group_counts[group][component] += 1
            largest_cases.append(dict(case=item["case"], reference=item["reference"], stage=name,
                                      component=component, twice_component_delta_ns=delta[component],
                                      twice_wall_delta_ns=sum(item["twice_delta_ns"].values())))
    largest_cases.sort(key=lambda r: -abs(r["twice_wall_delta_ns"]))
    return dict(by_stage=by_stage, by_group=group_counts, largest_cases=largest_cases[:10])


if __name__ == "__main__":
    print(json.dumps(analyze(), sort_keys=True, indent=2))
