"""Post hoc split of observed spare overruns. No fitted costs or rescoring."""

from collections import defaultdict
import json
from pathlib import Path
from statistics import median
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
ESTIMATE = {1: 85026667, 2: 149408167, 3: 214803500}


def split():
    replay = json.loads((ROOT / "replay.json").read_text())
    samples = []
    with ZipFile(ROOT / "raw.zip") as raw:
        for row in replay["rows"]:
            if row["variant"] < 0:
                if row["over_window"]:
                    raise ValueError("planning alone exceeded budget")
                continue
            case = row["case"]
            trace = json.loads(raw.read(f"run-001/{case}/trace.json"))
            budget = row["window_ms"] * 1_000_000
            events = trace["events"]
            index, = [i for i, event in enumerate(events) if event[:3] ==
                      ["start", row["variant"], "spare"]]
            start, scan, capture = events[index:index + 3]
            full = capture[-1] - events[index - 1][-1]
            if scan[0] != "scan" or capture[0] != "capture" or full != row["costs_ns"]["spare"]:
                raise ValueError("unexpected spare span")
            read = scan[-1] - start[-1]
            samples.append(dict(case=case, passes=scan[2], budget_ns=budget, spare_ns=full,
                                planning_ns=row["costs_ns"]["choose"], read_and_scan_ns=read,
                                lifecycle_ns=full - read, over=row["over_window"],
                                build_over=full > budget, scan_over=read > budget))
    groups = defaultdict(list)
    for sample in samples:
        groups[sample["passes"]].append(sample)
    by_pass = {}
    for passes, group in groups.items():
        by_pass[passes] = dict(n=len(group), predicted_ns=ESTIMATE[passes],
                               min_ns=min(r["spare_ns"] for r in group),
                               median_ns=median(r["spare_ns"] for r in group),
                               max_ns=max(r["spare_ns"] for r in group),
                               median_read_and_scan_ns=median(r["read_and_scan_ns"] for r in group),
                               over=sum(r["over"] for r in group),
                               build_over=sum(r["build_over"] for r in group),
                               scan_over=sum(r["scan_over"] for r in group))
    return dict(by_pass=by_pass, samples=samples)


if __name__ == "__main__":
    print(json.dumps(split(), indent=2, sort_keys=True))
