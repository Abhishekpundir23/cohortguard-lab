"""Recount publication delays and deliveries directly from the archived cases.

Reuse the previous standalone SQL classifier, independent of the runner,
dispatch code, replay implementation and summary generator.
"""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from runpy import run_path
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
DIGEST = "f1ca1246a77d48b39f8bb48c57a1ae016fa7b512319793c382b8b9f8f22ff8b2"
previous = run_path(str(ROOT.parent / "live" / "check.py"))
classify, require = previous["classify"], previous["require"]


def dist(values):
    x = sorted(values)
    return dict(count=len(x), min=x[0], median=median(x), p90=x[ceil(.9 * len(x)) - 1], max=x[-1])


def recount():
    data = (ROOT / "cases.jsonl").read_bytes()
    require(sha256(data).hexdigest() == DIGEST, "registry changed")
    cases = [json.loads(line) for line in data.splitlines()]
    pilot = json.loads((ROOT.parent / "calibrate" / "summary.json").read_bytes())
    costs = {k: ceil(pilot["operations_ns"][k]["median"]) for k in ("init", "choose", "commit")}
    costs["two_pass"] = ceil(pilot["regenerate_ns_by_passes"]["groups"]["2"]["median"])
    rows = [json.loads(line) for line in (ROOT / "rows.jsonl").read_text().splitlines()]
    summary = json.loads((ROOT / "summary.json").read_bytes())
    panels = defaultdict(dict)
    totals, samples = defaultdict(Counter), defaultdict(list)
    stages = defaultdict(lambda: defaultdict(list))
    transactions = 0
    with TemporaryDirectory() as temp, ZipFile(ROOT / "raw.zip") as archive:
        require(len(archive.namelist()) == len(set(archive.namelist())) == 298
                and archive.testzip() is None, "archive mismatch")
        require(archive.read("fixture.log").decode().splitlines() == [c["case"] for c in cases],
                "execution order changed")
        require(json.loads(archive.read("run-001/manifest.json"))["cases"] == cases
                and json.loads(archive.read("run-001/failures.json")) == [], "incomplete batch")
        for n, (spec, row) in enumerate(zip(cases, rows, strict=True)):
            folder = "run-001/" + spec["case"]
            path = Path(temp).resolve() / "ledger.sqlite"
            path.write_bytes(archive.read(folder + "/ledger.sqlite"))
            trace = json.loads(archive.read(folder + "/trace.json"))
            txs = json.loads(archive.read(folder + "/writers.json"))
            result = classify(path, spec, trace, costs)
            for key in ("stored", "timely", "strict", "promised", "protected", "recovered"):
                require(sorted(result[key]) == row[key], f"disputed {key} IDs")
            mode = spec["mode"]
            require(row["case"] == spec["case"] and mode == row["mode"] and
                    spec["warmup"] == (n < 2), "incorrect row binding")
            require([tx["ticket"] for tx in txs] == list(range(len(txs))), "ticket gap")
            acquired = sorted(txs, key=lambda t: t["acquired"])
            transactions += len(txs)
            if mode == "fifo":
                require(acquired == txs and all(a["released"] <= b["begin"]
                                               for a, b in zip(txs, txs[1:])), "FIFO bypass")
            if spec["warmup"]:
                continue
            counts = totals[mode]
            counts.update(stored=len(result["stored"]), strict=len(result["strict"]),
                          timely=len(result["timely"]), recovered=len(result["recovered"]),
                          missed_protected=len(result["protected"] - result["strict"]),
                          strict_recoveries=len(result["recovered"] & result["strict"]))
            if not spec["changes"]:
                samples[mode, spec["index"]].append(trace["elapsed_ns"])
            visible = {s for _, names, _ in trace["views"] for s in names}
            seen_services = []
            grants = iter(zip(trace["changes"], row["grant"], strict=True))
            lag = []
            for tx in acquired:
                if tx["lane"] == "service":
                    seen_services.append(tx["ticket"])
                    continue
                change, item = next(grants)
                passed = sum(ticket > tx["ticket"] for ticket in seen_services)
                require(item["passed"] == passed, "overtake count")
                counts.update(passed=passed, grants_passed=int(passed > 0),
                              unseen=int(change["source"] not in visible))
                lag.append(change["published_ns"] - change["scheduled_ns"])
                for k, value in dict(queue=tx["admit"] - tx["arrival"],
                                     acquire=tx["acquired"] - tx["begin"],
                                     commit=tx["committed"] - tx["executed"],
                                     total=lag[-1]).items():
                    require(value == item[k], "stage mismatch")
                    stages[mode][k].append(value)
            require(next(grants, None) is None and lag == row["publish_lag_ns"], "grant mismatch")
            panels[spec["index"], spec["repeat"]][mode] = (lag, result)
    differences, rescued, displaced = [], 0, 0
    for block in panels.values():
        x, a = block["fifo"]
        y, b = block["native"]
        require(a["protected"] == b["protected"], "different promises")
        differences.extend(f - n for f, n in zip(x, y, strict=True))
        rescued += len((a["strict"] - b["strict"]) & a["protected"])
        displaced += len((b["strict"] - a["strict"]) & a["protected"])
    paired = summary["fifo_minus_native"]
    require(dist(differences) == paired["publish_lag_delta_ns"] and
            (rescued, displaced) == (paired["rescued"], paired["displaced"]), "paired mismatch")
    noise = defaultdict(list)
    for (mode, _), times in samples.items():
        require(len(times) == 6, "lost repeat")
        mid = median(times)
        for t in times:
            for k in (mode, "pooled"):
                noise[k].append(abs(t - mid) / mid)
    for k, values in noise.items():
        require(dist(values) == summary["noise"][k]["unchanged"], "noise mismatch")
    for mode, counts in totals.items():
        expected = summary["modes"][mode]
        require(all(expected[k] == v for k, v in counts.items()), "count mismatch")
        require(all(dist(v) == expected["grant_ns"][k] for k, v in stages[mode].items()), "stage mismatch")
    return dict(verified=len(cases), transactions_including_warmups=transactions,
                measured_pairs=len(panels), totals=totals, paired_ns=dist(differences),
                unchanged_noise={k: dist(v) for k, v in noise.items()},
                rescued=rescued, displaced=displaced)


if __name__ == "__main__":
    print(json.dumps(recount(), indent=2, sort_keys=True))
