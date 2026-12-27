"""Independent check for the 108 completed cases in this evidence archive.

Run on an extracted, static copy after verifying the plan and archive hashes.
Rebuild each worker's origins from read events without importing the runner.
"""

from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import sys


def load(path):
    return json.loads(path.read_bytes())


def check(ok, *facts):
    if not ok:
        raise ValueError(facts)


def assess(db, raw):
    plan = raw["manifest"]["plan"]
    recipes = {o["task_id"]: o for o in plan["offers"]}
    decisions = {d["task_id"]: d for d in raw["decisions"]}
    arrivals = {a["task_id"] for a in raw["arrivals"]}
    check(len(recipes) == len(raw["decisions"]) == len(raw["arrivals"]) == 8)
    check(recipes.keys() == decisions.keys() == arrivals)
    changes = {c["source"]: c for c in raw["changes"]}
    boundaries = {c["source"]: c["scheduled_ns"] for c in plan["changes"]}
    check(boundaries == {s: c["scheduled_ns"] for s, c in changes.items()})
    check(not db.execute("select 1 from escrow_epoch_faults").fetchall())
    event_rows = db.execute("select sequence,kind,data from authority_events order by sequence")
    registered, revoked, captures, commits = set(), {}, {}, {}
    exposed = defaultdict(set)
    artifact_sources = defaultdict(set)
    for artifact, source in db.execute("select artifact_id,source_job_id from escrow_sources"):
        artifact_sources[artifact].add(source)
    n = Counter(cases=1, offered=len(recipes), admitted=len(arrivals))
    for i, (seq, kind, data) in enumerate(event_rows, 1):
        check(seq == i)
        e = json.loads(data)
        if kind == "register":
            registered.add(e["job_id"])
            check(
                (
                    e["tenant"],
                    e["destination"],
                    e["max_releases"],
                    e["byte_budget"],
                    e["expires_at"],
                )
                == ("tenant", "report-store", 10, 100000, None)
            )
        elif kind == "revoke":
            s = e["job_id"]
            check(s in registered and s not in revoked)
            revoked[s] = seq
            n["revocations"] += 1
        elif kind == "read":
            s = e["job_id"]
            check(s in registered and s not in revoked, "read order", seq, s)
            exposed[e["worker_id"], e["epoch"]].add(s)
        elif kind == "capture":
            a = e["artifact_id"]
            check(a not in captures)
            sources = exposed[e["worker_id"], e["epoch"]].copy()
            check(sources == artifact_sources[a] and e["job_id"] in sources)
            captures[a] = sources
        elif kind == "commit":
            t, a = e["effect_id"], e["artifact_id"]
            check(t not in commits and a in captures)
            check(captures[a].isdisjoint(revoked), "revoked origin before commit", seq, t, a)
            commits[t] = (a, seq)
        else:
            check(kind in ("start", "retire"))
    check(registered == set("ABC") and revoked.keys() == boundaries.keys())
    store = {}
    for t, s, destination, payload, a, s2, payload2, source_count in db.execute(
        """select e.effect_id,e.job_id,e.destination,e.payload,m.artifact_id,
                  a.job_id,a.payload,a.source_count
           from effects e left join escrow_effects m using(effect_id)
           left join escrow_artifacts a using(artifact_id)"""
    ):
        check(t in commits and commits[t][0] == a and source_count == len(captures[a]))
        check(destination == "report-store" and payload == payload2)
        check(s == s2 == recipes[t]["source"] == json.loads(payload)["source"] and s in captures[a])
        check(json.loads(payload)["task_id"] == t)
        store[t] = (a, len(payload))
    check(store.keys() == commits.keys())
    charged, releases, times = Counter(), Counter(), Counter()
    for t, recipe in recipes.items():
        d = decisions[t]
        source = recipe["source"]
        if len(d["attempts"]) > 1:
            n["repairs"] += 1
        replies = [
            (a["artifact_id"], st)
            for a in d["attempts"]
            for st in a["steps"]
            if st["op"] == "commit" and st["result"]["allowed"]
        ]
        if t not in commits:
            check(not replies and d["disposition"] != "stored")
            change = changes.get(source)
            if not change or change["invoked_ns"] > recipe["deadline"]:
                times["missed"] += 1
            elif change["returned_ns"] < recipe["arrival"]:
                times["withdrawn_before_arrival"] += 1
            elif change["returned_ns"] < recipe["deadline"]:
                times["canceled"] += 1
            else:
                times["uncertain"] += 1
            continue
        n["stored"] += 1
        a, seq = commits[t]
        ((artifact, op),) = replies
        check(
            artifact == a
            and op["result"]["sequence"] == seq
            and op["result"]["effect_id"] == t
            and not op["result"]["replayed"]
        )
        releases[source] += 1
        for s in captures[a]:
            charged[s] += store[t][1]
        if not captures[a].isdisjoint(revoked):
            n["stored_before_origin_revoke"] += 1
        ack = op["end_ns"]
        ontime = ack <= recipe["deadline"]
        early = all(ack < boundaries[s] for s in captures[a] if s in boundaries)
        times["on_time" if ontime else "late"] += 1
        n["confirmed"] += int(ontime)
        n["credited"] += int(ontime and early)
        n["repair_stored"] += int(len(d["attempts"]) == 2)
        n["repair_credited"] += int(len(d["attempts"]) == 2 and ontime and early)
        n["crossing"] += int(not early)
    grants = set()
    for s, revoked_flag, used, count in db.execute(
        "select job_id,revoked,bytes_used,releases_used from jobs"
    ):
        grants.add(s)
        check(
            revoked_flag == (s in revoked)
            and used == charged[s] <= 100000
            and count == releases[s] <= 10,
            "grant accounting",
            s,
        )
    check(grants == registered)
    return n, times


def main(path):
    summary = load(path / "summary.json")
    check(summary["complete"] and len(summary["cases"]) == 108 and not summary["failed"])
    registry = load(path / "manifest.json")
    check(
        registry["mode"] == "matrix" and registry["names"] == [f"matrix-{i:03}" for i in range(108)]
    )
    totals = defaultdict(Counter)
    for case, plan, score in zip(
        registry["names"], registry["cases"], summary["cases"], strict=True
    ):
        check(score["case"] == case and score["status"] == "ok", case)
        folder = path / case / "data"
        raw = load(folder / "observations.json")
        check(raw["case"] == case and raw["complete"] and raw["manifest"] == plan)
        uri = (folder / "ledger.sqlite").resolve().as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            values, timing = assess(db, raw)
        for key in ("offered", "admitted", "stored", "confirmed", "credited", "repairs"):
            check(values[key] == score[key], case, key, values[key], score[key])
        check(timing == score["timing"], case, timing, score["timing"])
        totals[plan["policy"]].update(values)
        totals[plan["policy"]].update(timing)
    print(json.dumps(totals, indent=2, sort_keys=True))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
