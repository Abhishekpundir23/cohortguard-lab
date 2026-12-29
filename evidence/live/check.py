"""Independently count credits from the published ledgers, origins and replies.

This audit imports no scheduler, runner or lab verifier. The comparison of
pairs with identical service orders is a post hoc timing diagnostic.
"""

from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
DIGEST = "dc4d130cd8cea7ce4b2c505cb466cfb97e916e972bba8f3bd03cf42eca9d332b"


def require(test, message):
    if not test:
        raise ValueError(message)


def classify(path, spec, trace, costs):
    jobs = spec["jobs"]
    slot = costs["choose"] + costs["commit"]
    targets = "ABCDEF"
    trigger = dict(spec["changes"])
    due = []
    for _, _, _, label in jobs:
        if label < 17:
            due.append(slot * (label - 3))
        else:
            due.append(6 * slot + costs["two_pass"] + (label - 17) * slot)
    projected = costs["init"]
    fixed = []
    for i in sorted(range(6), key=lambda i: (due[i], i)):
        projected += slot
        if projected <= due[i]:
            fixed.append(i)
    protected = {i for i in fixed if not any(
        s in trigger and trigger[s] <= due[i] for s in (targets[i], jobs[i][0]))}
    require(due == trace["due"] and sorted(fixed) == trace["promised"], "wrong initial forecast")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        origins = defaultdict(set)
        for artifact, source in db.execute("SELECT artifact_id,source_job_id FROM escrow_sources"):
            origins[artifact].add(source)
        stored = dict(db.execute("SELECT effect_id,artifact_id FROM effects JOIN escrow_effects "
                                 "USING(effect_id)"))
        withdrawn, authorized = set(), {}
        for kind, raw in db.execute("SELECT kind,data FROM authority_events ORDER BY sequence"):
            event = json.loads(raw)
            if kind == "revoke":
                withdrawn.add(event["job_id"])
            if kind == "commit":
                artifact = event["artifact_id"]
                require(origins[artifact] and not origins[artifact].intersection(withdrawn),
                        "unauthorized commit")
                require(event["effect_id"] not in authorized, "repeated effect")
                authorized[event["effect_id"]] = artifact
        require(stored == authorized and set(trigger) == withdrawn, "ledger disagreement")

    strict, timely, recovered, trigger_overlap = set(), set(), set(), set()
    order = []
    refused = 0
    for action in trace["actions"]:
        i, retry = action["i"], action["retry"]
        order.append((i, retry))
        for op, start, reply, reason in action["calls"]:
            if op != "store":
                continue
            if reason == "source_revoked":
                refused += 1
                continue
            artifact = stored.pop(f"q{i}")
            require(reason == "committed" and artifact == f"q{i}-{retry}", "missing successful call")
            dependencies = {targets[i]}
            if not retry and jobs[i][0]:
                dependencies.add(jobs[i][0])
            require(origins[artifact] == dependencies, "wrong provenance")
            if retry:
                recovered.add(i)
            limit = min((trigger[s] for s in dependencies if s in trigger), default=float("inf"))
            if start < limit <= reply:
                trigger_overlap.add(i)
            if reply <= due[i]:
                timely.add(i)
                if reply < limit:
                    strict.add(i)
    require(not stored, "effect without acknowledgment")
    return dict(promised=set(fixed), protected=protected, stored={int(x[1:]) for x in authorized},
                strict=strict, timely=timely, recovered=recovered, overlap=trigger_overlap,
                denied=refused, order=order)


def recount():
    data = (ROOT / "cases.jsonl").read_bytes()
    require(sha256(data).hexdigest() == DIGEST, "bad registry")
    cases = [json.loads(line) for line in data.splitlines()]
    summary = json.loads((ROOT / "summary.json").read_text())
    pilot = json.loads((ROOT.parent / "calibrate" / "summary.json").read_text())
    costs = {key: ceil(pilot["operations_ns"][key]["median"]) for key in ("init", "choose", "commit")}
    costs["two_pass"] = ceil(pilot["regenerate_ns_by_passes"]["groups"]["2"]["median"])
    scored = {r["case"]: r for r in map(json.loads, (ROOT / "rows.jsonl").read_text().splitlines())}
    require(len(scored) == len(cases) == 205, "incomplete replay")
    pairs = defaultdict(dict)
    counts, samples = defaultdict(Counter), defaultdict(list)
    with TemporaryDirectory() as temp, ZipFile(ROOT / "raw.zip") as archive:
        require(archive.testzip() is None and len(archive.namelist()) ==
                len(set(archive.namelist())) == 414, "archive mismatch")
        require(archive.read("fixture.log").decode().splitlines() == [s["case"] for s in cases],
                "wrong execution order")
        require(json.loads(archive.read("run-001/manifest.json"))["cases"] == cases
                and json.loads(archive.read("run-001/failures.json")) == [], "wrong batch")
        for pos, spec in enumerate(cases):
            name = spec["case"]
            trace = json.loads(archive.read(f"run-001/{name}/trace.json"))
            path = Path(temp).resolve() / "ledger.sqlite"
            path.write_bytes(archive.read(f"run-001/{name}/ledger.sqlite"))
            result = classify(path, spec, trace, costs)
            row = scored[name]
            for k in ("promised", "protected", "stored", "strict", "timely", "recovered"):
                require(sorted(result[k]) == row[k], f"wrong {k} IDs")
            require(row["denied"] == result["denied"] and row["elapsed_ns"] == trace["elapsed_ns"],
                    "incorrect refusal count or timing")
            require(spec["warmup"] == (pos < 5), "misclassified warmup")
            if pos < 5:
                continue
            policy = spec["rule"]
            pairs[spec["index"], spec["repeat"]][policy] = result
            samples[spec["index"], policy, bool(spec["changes"])].append(trace["elapsed_ns"])
            for key in ("stored", "strict", "timely", "recovered", "protected"):
                counts[policy][key] += len(result[key])
            counts[policy].update(denied=result["denied"],
                                  missed_protected=len(result["protected"] - result["strict"]),
                                  strict_recoveries=len(result["strict"] & result["recovered"]),
                                  successes_straddling_trigger=len(result["overlap"]),
                                  timely_excluded_by_trigger=len(result["timely"] - result["strict"]))
    for policy, totals in counts.items():
        for k, v in totals.items():
            if k in ("successes_straddling_trigger", "timely_excluded_by_trigger"):
                continue
            require(v == summary["policies"][policy][k], "totals disagree")
    noise = defaultdict(list)
    for (_, _, changed), times in samples.items():
        require(len(times) == 5, "repeats missing")
        mid = median(times)
        noise["changed" if changed else "unchanged"].extend(abs(t - mid) / mid for t in times)
    p90 = {k: sorted(times)[ceil(0.9 * len(times)) - 1] for k, times in noise.items()}
    for k, value in p90.items():
        require(value == summary["noise"][k]["p90"], "noise mismatch")

    orders = defaultdict(Counter)
    for panel in pairs.values():
        a, b = panel["reserve"], panel["priced"]
        key = "same_order" if a["order"] == b["order"] else "changed_order"
        require(a["protected"] == b["protected"], "pair has different promises")
        gained = a["strict"] - b["strict"]
        lost = b["strict"] - a["strict"]
        orders[key].update(pairs=1, strict_set_changed=int(a["strict"] != b["strict"]),
                           rescued=len(gained & a["protected"]), displaced=len(lost & a["protected"]),
                           gained_strict=len(gained), lost_strict=len(lost))
    primary = summary["reserve_minus_control"]["priced"]
    for k in ("pairs", "rescued", "displaced", "gained_strict", "lost_strict"):
        require(sum(c[k] for c in orders.values()) == primary[k], "paired counts disagree")
    return dict(verified=len(cases), measured=len(cases) - 5, policies=dict(counts),
                p90_relative_deviation=p90, exploratory_reserve_vs_priced=dict(orders))


if __name__ == "__main__":
    print(json.dumps(recount(), indent=2, sort_keys=True))
