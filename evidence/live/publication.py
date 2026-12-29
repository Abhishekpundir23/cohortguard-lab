"""Post hoc decomposition of publisher lag and paired order differences."""

from collections import defaultdict
import json
from pathlib import Path
from statistics import median
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent


def distribution(samples):
    times = sorted(samples)
    return dict(count=len(times), min=times[0], median=median(times),
                p90=times[(9 * len(times) - 1) // 10], max=times[-1])


def detail(row, trace):
    calls = [call for a in trace["actions"] for call in a["calls"] if call[0] == "store"]
    return dict(case=row["case"], order=row["order"], strict=row["strict"],
                requests=trace["changes"], views=trace["views"],
                store_ns=[end - start for _, start, end, reason in calls])


def diagnose():
    rows = [json.loads(r) for r in (ROOT / "rows.jsonl").read_bytes().splitlines()]
    samples = defaultdict(list)
    pairs = defaultdict(dict)
    after_last_store = never_visible = unseen_cases = tie = 0
    with ZipFile(ROOT / "raw.zip") as z:
        for row in rows:
            if row["warmup"]:
                continue
            trace = json.loads(z.read("run-001/" + row["case"] + "/trace.json"))
            if row["rule"] in ("reserve", "priced"):
                pairs[row["index"], row["repeat"]][row["rule"]] = detail(row, trace)
            if not trace["changes"]:
                continue
            last = max(end for a in trace["actions"] for op, _, end, _ in a["calls"] if op == "store")
            # The final inbox snapshot may only cancel pending work. Include it.
            observed = set(trace["views"][-1][1])
            unseen_cases += not observed
            for n, c in enumerate(trace["changes"]):
                due, start, end, publish = [c[k + "_ns"] for k in
                                            ("scheduled", "invoked", "returned", "published")]
                samples["trigger_to_invocation"].append(start - due)
                samples["invocation_to_return"].append(end - start)
                samples["return_to_inbox"].append(publish - end)
                samples[f"trigger_to_inbox_request_{n + 1}"].append(publish - due)
                after_last_store += publish > last
                tie += publish == last
                never_visible += c["source"] not in observed
    changed = []
    for (index, repeat), arm in sorted(pairs.items()):
        if arm["reserve"]["order"] != arm["priced"]["order"]:
            changed.append(dict(index=index, repeat=repeat, **arm))
    return dict(ns={k: distribution(v) for k, v in samples.items()},
                published_after_last_store_return=after_last_store, tied_with_last_return=tie,
                publications_unseen_in_any_view=never_visible,
                changed_cases_with_no_visible_update=unseen_cases,
                order_differences=changed)


if __name__ == "__main__":
    print(json.dumps(diagnose(), indent=2, sort_keys=True))
