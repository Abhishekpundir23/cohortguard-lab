"""Exploratory stability of customer outcomes across the six primary repeats."""

from collections import Counter, defaultdict
import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
HISTORIES = {(), ("VX",), ("VY",), ("VX", "VY")}


def summarize(rows):
    histories = defaultdict(lambda: defaultdict(dict))
    for row in rows:
        history = tuple(row["changes"])
        if history in HISTORIES:
            if row["allowed"] != 63 or row["timely"] & ~63:
                raise ValueError("invalid primary masks")
            samples = histories[row["index"], history][row["rule"]]
            repeat = row["repeat"]
            if repeat in samples:
                raise ValueError("duplicate repeat")
            samples[repeat] = row["timely"]
    if set(histories) != {(i, h) for i in (0, 2, 55, 61) for h in HISTORIES}:
        raise ValueError("missing queue or history")
    totals, observations = defaultdict(Counter), []
    for (index, history), values in sorted(histories.items()):
        if set(values) != {"serial", "atomic"} or any(
                set(s) != set(range(6)) for s in values.values()):
            raise ValueError("missing rule or repeat")
        stats = totals["+".join(history) or "unchanged"]
        for i, customer in enumerate("ABCDEF"):
            bits = {rule: "".join(str(mask[j] >> i & 1) for j in range(6))
                    for rule, mask in values.items()}
            old, new = bits["serial"], bits["atomic"]
            gain = sum(a < b for a, b in zip(old, new))
            loss = sum(a > b for a, b in zip(old, new))
            stats.update(identities=1, serial_varies=int(len(set(old)) > 1),
                         atomic_varies=int(len(set(new)) > 1), gains=gain, losses=loss,
                         only_gains=int(gain > 0 and not loss), only_losses=int(loss > 0 and not gain),
                         mixed=int(gain > 0 and loss > 0), always_gain=int(gain == 6),
                         always_loss=int(loss == 6), unchanged=int(gain == loss == 0))
            observations.append(dict(index=index, changes=history, customer=customer, **bits))
    return dict(totals=totals, identities=observations)


def check_losses(rows):
    """List all pairs losing a timely id and every request above one second."""
    output = []
    with ZipFile(ROOT / "raw.zip") as archive:
        for i in range(0, len(rows), 2):
            old, new = sorted(rows[i:i + 2], key=lambda r: r["rule"] == "atomic")
            lost = old["timely"] & ~new["timely"]
            if not lost and max(r["costs_ns"]["wall"] for r in (old, new)) <= 1_000_000_000:
                continue
            details = dict(lost=[c for j, c in enumerate("ABCDEF") if lost >> j & 1],
                           index=old["index"], changes=old["changes"], repeat=old["repeat"])
            for r in (old, new):
                trace = json.loads(archive.read("run-001/" + r["case"] + "/trace.json"))
                times = [t["committed"] - t["executed"] for t in trace["transactions"]
                         if t["arrival"] >= trace["request"]]
                if len(times) != r["tickets"] - 11:
                    raise ValueError("setup transactions mixed with service")
                details[r["rule"]] = dict(case=r["case"], wall_ns=r["costs_ns"]["wall"],
                                          cpu_ns=r["costs_ns"]["cpu"], commit_ns=sum(times),
                                          longest_commit_ns=max(times))
            output.append(details)
    return output


if __name__ == "__main__":
    records = [json.loads(line) for line in (ROOT / "rows.jsonl").read_text().splitlines()]
    print(json.dumps(dict(summarize(records), selected_pairs=check_losses(records)),
                     sort_keys=True, indent=2))
