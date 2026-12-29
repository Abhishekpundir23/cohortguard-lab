"""Post hoc timing splits. No reruns, counterfactual deadlines or input selection."""

from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent


def diagnose():
    rows = list(map(json.loads, (ROOT / "rows.jsonl").read_text().splitlines()))
    requests, retries = defaultdict(list), []
    with ZipFile(ROOT / "raw.zip") as archive:
        for r in rows:
            if r["warmup"]:
                continue
            mode = r["mode"]
            trace = json.loads(archive.read("run-001/" + r["case"] + "/trace.json"))
            changes = trace["changes"]
            for n, timing in enumerate(r["grant"]):
                previous_end = changes[n-1]["published_ns"] if n else 0
                blocked = max(0, previous_end - changes[n]["scheduled_ns"])
                requests[mode, n+1].append(dict(timing, earlier_publication=blocked))
            refused = {}
            for action in trace["actions"]:
                i = action["i"]
                calls = {op: (start, end, reason) for op, start, end, reason in action["calls"]}
                if not action["retry"]:
                    if calls["store"][2] == "source_revoked":
                        refused[i] = calls["store"][1]
                    continue
                if "scan" not in calls:
                    continue
                start, end, _ = calls["scan"]
                due = trace["due"][i]
                if i in r["strict"]:
                    bucket = "strict"
                elif refused[i] >= due:
                    bucket = "deadline_reached_at_refusal"
                elif refused[i] + (end - start) > due:
                    bucket = "scan_exceeded_remaining_time"
                else:
                    bucket = "other_miss"
                retries.append(dict(mode=mode, case=r["case"], index=r["index"], report=i,
                                    refused_ns=refused[i], due_ns=due, scan_ns=end-start,
                                    scan_started_ns=start, group=bucket))
    report = {}
    for mode in ("native", "fifo"):
        parts = {}
        for ordinal in (1, 2):
            group = requests[mode, ordinal]
            parts[ordinal] = dict(count=len(group),
                                  overtaken=sum(t["passed"] > 0 for t in group),
                                  earlier_unpublished=sum(t["earlier_publication"] > 0 for t in group),
                                  median_ns={k: median(t[k] for t in group) for k in
                                             ("dispatch", "earlier_publication", "queue", "acquire",
                                              "execute", "commit", "total")})
        work = [t for t in retries if t["mode"] == mode]
        report[mode] = dict(requests=parts, scans=len(work),
                            by_outcome=Counter(t["group"] for t in work),
                            scan_ns=sum(t["scan_ns"] for t in work),
                            missed_scan_ns=sum(t["scan_ns"] for t in work if t["group"] != "strict"))
    return dict(modes=report, retries=retries)


if __name__ == "__main__":
    print(json.dumps(diagnose(), indent=2, sort_keys=True))
