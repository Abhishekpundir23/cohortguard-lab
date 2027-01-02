"""Post hoc timing decomposition. Read only the verified rows and raw traces."""

from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent


def read(name):
    return [json.loads(line) for line in (ROOT / name).read_text().splitlines()]


def quantiles(samples):
    n = len(samples)
    return dict(n=n, median_ns=median(samples), p90_ns=sorted(samples)[(9 * n - 1) // 10],
                max_ns=max(samples))


def parts(row, trace, customer):
    """Partition a post-settlement response into nonoverlapping elapsed intervals."""
    settled = trace["settled"]
    early_end = max([settled] + [end for kind, i, _, _, _, _, end in trace["events"]
                                 if kind == "commit" and i in row["launched"]])
    finish = trace["request"] + row["finishes_ns"][customer]
    if finish < early_end:
        return None
    return dict(opening=row["opening_ns"], resolution=row["settlement_ns"],
                blocked=early_end - settled, remainder=finish - early_end)


def diagnose():
    specs = {s["case"]: s for s in read("cases.jsonl")}
    rows = read("rows.jsonl")
    groups = defaultdict(dict)
    costs, overshoot = defaultdict(list), defaultdict(list)
    pairs, losses, per_pair = defaultdict(Counter), [], []
    slow = {}
    with ZipFile(ROOT / "raw.zip") as archive:
        def trace(r):
            return json.loads(archive.read(f'run-001/{r["case"]}/trace.json'))

        for r in rows:
            groups[r["index"], r["scenario"], r["repeat"]][r["rule"]] = r
            if r["scenario"] in ("unrelated", "delayed"):
                continue
            t = trace(r)
            overshoot[r["rule"]].append(r["overshoot_ns"])
            if r["rule"] != "guard":
                continue
            costs["opening"].append(r["opening_ns"])
            costs["plan"].append(r["plan_ns"])
            for i, stamp, stopped in t["launches"]:
                if stopped:
                    continue
                end = next(e[-1] for e in t["events"] if e[0] == "commit" and e[1] == i)
                job = specs[r["case"]]["jobs"][i]
                route = next(e[3] for e in t["events"] if e[0] == "commit" and e[1] == i)
                name = "V" if route == "V" else f"D{job[1]}"
                costs[name].append(end - stamp)
                costs["remaining_at_visibility"].append(max(0, end - t["settled"]))

        for (_, scenario, _), group in groups.items():
            g, w, e = (group[r] for r in ("guard", "wait", "eager"))
            spec = specs[g["case"]]
            plan = "control" if scenario in ("delayed", "unrelated") else (
                "equal" if g["plan"] == e["plan"] else "different")
            pairs[plan].update(cases=1, same_launches=int(g["launched"] == e["launched"]),
                               gain=(g["timely"] & ~e["timely"]).bit_count(),
                               loss=(e["timely"] & ~g["timely"]).bit_count())
            per_pair.append(dict(guard=g["case"], wait=w["case"], eager=e["case"], plan=plan,
                                 guard_gain=g["timely"] & ~w["timely"],
                                 guard_loss=w["timely"] & ~g["timely"]))
            for i, (_, _, due) in enumerate(spec["jobs"]):
                if not ((w["timely"] & ~g["timely"]) >> i & 1):
                    continue
                delta = g["finishes_ns"][i] - w["finishes_ns"][i]
                for r in (g, w):
                    t = trace(r)
                    # Exclude the 11 initial grant registrations from request service.
                    commits = [tx["committed"] - tx["executed"] for tx in t["transactions"][11:]]
                    slow[r["case"]] = dict(index=r["index"], wall_ns=r["wall_ns"],
                                           commit_ns=sum(commits), max_commit_ns=max(commits),
                                           launched=r["launched"], cpu_ns=r["cpu_ns"])
                values = [parts(r, trace(r), i) for r in (g, w)]
                diff = None
                if all(values):
                    diff = {k: values[0][k] - values[1][k] for k in values[0]}
                    if sum(diff.values()) != delta:
                        raise ValueError("inconsistent elapsed time")
                losses.append(dict(guard=g["case"], wait=w["case"], customer="ABCDEF"[i],
                                   scenario=scenario, due_ns=due, delta_ns=delta,
                                   wait_margin_ns=due - w["finishes_ns"][i],
                                   guard_late_ns=g["finishes_ns"][i] - due,
                                   guard_minus_wait_ns=diff))
    return dict(guard_vs_eager=pairs, guard_service={k: quantiles(v) for k, v in costs.items()},
                overshoot={k: quantiles(v) for k, v in overshoot.items()},
                guard_losses=losses, loss_pairs=slow, matched=per_pair)


if __name__ == "__main__":
    print(json.dumps(diagnose(), indent=2, sort_keys=True))
