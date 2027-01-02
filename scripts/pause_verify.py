"""Check the selected functional ledgers against the archived report identities."""

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from zipfile import ZipFile

from cohortguard.deadline import check
from cohortguard.resources import summarize
from .drain_replay import _load
from .pause_conformance import MODES, inspect, schedule
from .pause_replay import SOURCE, analyze, inputs


def identities(db):
    return {key: row for key, *row in db.execute("""
        SELECT effect_id,artifact_id,job_id,worker_id,epoch,destination,payload
        FROM effects JOIN escrow_effects USING(effect_id)""")}


def verify(path):
    manifest = _load(path / "observations.json")
    usage = summarize(manifest["before"], manifest["after"])
    check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64}
          and usage["cpu_delta_usec"] > 0 and not any(usage["memory_events_delta"].values())
          and 74 * 1048576 <= usage["memory_peak_bytes"] <= 268435456
          and (usage["pids_peak"] is None or usage["pids_peak"] <= 64), "resource mismatch")
    selected = iter(manifest["checks"])
    names, effects, refusals = [], Counter(), Counter()
    with ZipFile(SOURCE / "raw.zip") as z:
        for spec, row, ref, trace in inputs():
            result = analyze(spec, row, ref, trace)
            if not result["results"].get("boundary", {}).get("moves", {}).get("0"):
                continue
            case = spec["case"]
            names.append(case)
            entry = next(selected, None)
            plan = schedule(trace, result)
            check(entry and entry["case"] == case and entry["plan"] == plan, "selection changed")
            folder = path / case
            check({p.name for p in folder.iterdir()} == {m + ".sqlite" for m in MODES}, "case files")
            with closing(sqlite3.connect(":memory:")) as db:
                db.deserialize(z.read(f"run-001/{case}/ledger.sqlite"))
                baseline = identities(db)
            original = [e[1] for e in trace["events"] if e[0] == "commit"]
            moved = original.copy()
            job = plan["job"]
            moved.remove(job)
            moved.insert(moved.index(plan["after"]) + 1, job)
            check([x["mode"] for x in entry["observations"]] == list(MODES), "missing mode")
            for obs in entry["observations"]:
                mode = obs["mode"]
                target = folder / (mode + ".sqlite")
                denied = job if mode == "withdraw" else None
                count = inspect(target, spec, trace["events"], denied)
                check(obs["effects"] == count, "wrong release count")
                effects[mode] += count
                expected = baseline.copy()
                order = list(original if mode == "original" else moved)
                if denied is not None:
                    del expected[f"q{job}"]
                    order.remove(job)
                    reason = {"observe": "observe", "compute": "revalidate",
                              "retire": "commit", "commit": "commit"}[plan["boundary"]]
                    check(obs["refused"] == reason, "wrong refusal")
                    refusals[reason] += 1
                else:
                    check(obs["refused"] is None, "unexpected refusal")
                with closing(sqlite3.connect(target.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                    check(expected == identities(db), "effect differs from original experiment")
                    stored = [(int(t), key) for t, key in db.execute(
                        "SELECT created_at,effect_id FROM effects ORDER BY created_at")]
                calls = obs["calls"]
                check([c[0] for c in calls] == list(range(12, 12 + len(calls))), "bad logical ticks")
                replies = [(c[0], f"q{c[2]}") for c in calls if c[1] == "commit" and c[-1] == "committed"]
                check(replies == stored and [key for _, key in stored] == [f"q{i}" for i in order],
                      "reply order changed")
    check(not list(selected) and {p.name for p in path.iterdir()} == set(names) | {"observations.json"},
          "unexpected evidence")
    return dict(cases=names, effects=effects, refusals=refusals, usage=usage)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(verify(parser.parse_args().directory), indent=2, sort_keys=True))
