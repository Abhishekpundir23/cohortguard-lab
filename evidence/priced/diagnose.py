"""Post hoc timing attribution and ID differences for the frozen route trial."""

from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent


def diagnose(rows, summary, config):
    decisions, histories, prices, largest = (defaultdict(Counter) for _ in range(4))
    paired = {(r["index"], r["block"]): r for r in rows if r["rule"] == "reactive"}
    operations = defaultdict(list)
    by_plan = defaultdict(Counter)
    for row in rows:
        rule, index, mask = row["rule"], row["index"], row["timely"]
        history = "+".join(row["changes"]) or "unchanged"
        decisions[str(index)][rule + " " + row["plan"][0] + " " + str(row["plan"][1])] += 1
        histories[history].update(row["counts"])
        histories[history]["terminal"] += 6 - row["allowed"].bit_count()
        for item in row["builds"]:
            key = "V" if item["route"] == "V" else "D" + str(item["mib"])
            operations[key].append(item["build_ns"])
        for call in row["calls"]:
            operations["store" if call["reason"] == "committed" else "deny"].append(call["ns"])
        operations["publish"].extend(row["withdrawals"])
        base = paired[index, row["block"]]
        decision = "same" if row["plan"] == base["plan"] else "switch"
        scenario = "stress" if row["block"] >= 15 else "primary"
        by_plan[f"{scenario} {rule} {decision}"].update(
            cases=1, timely=mask.bit_count(), gain=(mask & ~base["timely"]).bit_count(),
            loss=(base["timely"] & ~mask).bit_count(), order_changed=int(row["order"] != base["order"]))

    for k, samples in operations.items():
        prices[k].update(n=len(samples), median_ns=median(samples), minimum_ns=min(samples),
                         maximum_ns=max(samples), below_quartile=sum(
                             t < config["profiles"][0][k] for t in samples),
                         above_quartile=sum(t > config["profiles"][2][k] for t in samples))
    for row in summary["outliers"]:
        largest[row["group"]][row["largest"]] += 1
    return dict(live_plans=decisions, effects=histories, prices=prices,
                largest_absolute_stage_shift=largest, vs_reactive=by_plan)


if __name__ == "__main__":
    data = [json.loads(line) for line in (ROOT / "rows.jsonl").read_text().splitlines()]
    replay = json.loads((ROOT / "replay.json").read_text())
    config = json.loads((ROOT / "prices.json").read_text())
    print(json.dumps(diagnose(data, replay, config), indent=2, sort_keys=True))
