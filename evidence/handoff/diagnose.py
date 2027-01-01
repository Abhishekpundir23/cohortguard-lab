"""Exploratory accounting of wall time, input decisions and discarded work."""

from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
from statistics import median
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent


def diagnose():
    rows = [json.loads(line) for line in (ROOT / "rows.jsonl").read_text().splitlines()]
    results, phases = defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
    durations, waits, per_block = defaultdict(list), defaultdict(list), defaultdict(dict)
    exceptions = []
    with ZipFile(ROOT / "raw.zip") as archive:
        for row in rows:
            trace = json.loads(archive.read(f"run-001/{row['case']}/trace.json"))
            rule, name = row["rule"], row["scenario"]
            per_block[name, row["repeat"]][rule] = row
            start, end = trace["request"], trace["end"]
            txs = trace["transactions"][11:]
            if not all(start <= tx["arrival"] <= tx["released"] <= end for tx in txs):
                raise ValueError("unexpected setup transaction")
            changes = sum(tx["committed"] - tx["executed"] for tx in txs)
            row["commit_ns"] = changes
            run = sum(tx["executed"] - tx["acquired"] for tx in txs)
            other = row["wall_ns"] - changes - run
            if other < 0 or row["wall_ns"] != end - start:
                raise ValueError("service accounting mismatch")
            durations[rule].append(row["wall_ns"])
            waits[rule].extend(d for _, d in row["waits_ns"] if d < 0)
            first = row["first"][0]
            info = results[rule]
            info.update(commit_ns=changes, execute_ns=run, other_ns=other,
                        before_first=int(first == "job_revoked"),
                        requested=int(bool(trace["checks"][0][2])),
                        withheld=int(first in ("cancel", "park")),
                        transfer_pending=int(first == "sent" and bool(trace["checks"][0][2])),
                        restarted=int(any(i == 0 and e == 2 for i, e, *_ in row["replies"])),
                        none_timely_with_effects=int(bool(row["replies"]) and not row["timely"]))
            if "discarded_epoch" in row["costs_ns"]:
                info["discarded_epochs"] += 1
            data = phases[name][rule]
            data["discarded_epoch_ns"] += row["costs_ns"].get("discarded_epoch", 0)
            data.update(cases=1, extra_observation=int(name == "aborted" and row["observations"] > 6),
                        resumed=int(row["first"] == ["park", "sent"]),
                        suppressed=int(first in ("cancel", "park")),
                        refused=row["counts"].get("refused", 0),
                        blocked_by_grants=int(first == "job_revoked"),
                        denied_bytes=row["denied_bytes"])
    for rule, info in results.items():
        info.update(median_wall_ns=median(durations[rule]), max_wall_ns=max(durations[rule]),
                    min_wall_ns=min(durations[rule]),
                    commit_share_ppm=round(Fraction(info["commit_ns"] * 1000000, sum(durations[rule]))),
                    late_notices=len(waits[rule]), median_late_ns=-median(waits[rule]))
    pairs = Counter()
    for block in per_block.values():
        park, cancel = block["park"], block["cancel"]
        if len({row["timely"] for row in block.values()}) > 1:
            exceptions.append({rule: {key: row[key] for key in (
                "case", "scenario", "repeat", "timely", "wall_ns", "commit_ns", "cpu_ns")}
                               for rule, row in block.items()})

        def logical(row):
            return [r[:3] for r in row["replies"]]
        pairs.update(blocks=1, same_released_epochs=int(logical(park) == logical(cancel)),
                     fewer_observations=int(park["observations"] < cancel["observations"]),
                     fewer_sent=int(park["counts"].get("sent", 0) < cancel["counts"].get("sent", 0)))
    return dict(arms=results, scenarios=phases, park_vs_cancel=pairs, differing_deadlines=exceptions)


if __name__ == "__main__":
    print(json.dumps(diagnose(), sort_keys=True, indent=2))
