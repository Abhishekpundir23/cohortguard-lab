"""Independent recount from the pending trial's registry, service traces and SQLite bytes."""

from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1] / "pending"
RULES = {"wait", "cancel", "eager", "slack", "guard"}
HISTORIES = {"short", "middle", "long", "abort", "customer", "unrelated", "delayed"}
CLOCKS = ("arrival", "admit", "begin", "acquired", "executed", "committed", "closed", "released")
STAGES = ("admission", "open", "begin", "execute", "commit", "close", "release")


def require(test, reason):
    if not test:
        raise ValueError(reason)


def replies(db, trace):
    """Pair each service acknowledgment with a unique authorized, captured effect."""
    spec = trace["spec"]
    revoked = {j for j, in db.execute("SELECT job_id FROM jobs WHERE revoked=1")}
    require(revoked == set(spec["changes"]), "wrong withdrawal")
    eligible = {i for i, (group, _, _) in enumerate(spec["jobs"])
                if revoked.isdisjoint(("ABCDEF"[i], "DATA")) and {"D" + group, "V" + group} - revoked}
    for table in ("effects", "escrow_effects", "escrow_artifacts"):
        require(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == len(eligible),
                "missing or unexpected report")
    stored = {key: (artifact, job, slot, epoch, created, captured)
              for key, artifact, job, slot, epoch, created, captured in db.execute("""
                  SELECT e.effect_id, a.artifact_id, e.job_id, e.worker_id, e.epoch,
                         e.created_at, a.captured_at
                  FROM effects e JOIN escrow_effects x ON e.effect_id=x.effect_id
                  JOIN escrow_artifacts a ON a.artifact_id=x.artifact_id
                  WHERE e.payload=a.payload AND e.job_id=a.job_id AND e.worker_id=a.worker_id
                    AND e.epoch=a.epoch AND e.destination='report-store'""")}
    require(stored.keys() == {f"q{i}" for i in eligible}, "effect differs from escrow")
    sources = defaultdict(set)
    for artifact, grant in db.execute("SELECT artifact_id,source_job_id FROM escrow_sources"):
        sources[artifact].add(grant)
    previous, frozen, ends = trace["request"], {}, {}
    for kind, i, epoch, route, result, begin, end in trace["events"]:
        require(type(begin) is int and type(end) is int and previous <= begin <= end <= trace["end"],
                "invalid service clock")
        previous = end
        if kind == "capture":
            require(result == "captured" and i not in frozen, "invalid capture")
            frozen[i] = (epoch, route, begin, end)
        elif kind == "commit":
            require(result == "committed" and i in frozen and i not in ends, "invalid release")
            version, recipe, start, stop = frozen.pop(i)
            artifact, job, slot, recorded, created, captured = stored[f"q{i}"]
            require((version, recipe) == (epoch, route) and start <= captured <= stop
                    and begin <= created <= end, "reply disagrees with ledger")
            require((artifact, job, slot, recorded) == (f"q{i}-{epoch}", "ABCDEF"[i], f"slot-{i}", epoch)
                    and sources.pop(artifact) == {job, "DATA", route + spec["jobs"][i][0]}
                    and route + spec["jobs"][i][0] not in revoked, "wrong origin")
            ends[i] = end
    require(not sources and not frozen and ends.keys() == eligible, "incomplete report history")
    return ends


def partition(trace, start, stop):
    """Walk all service spans and assign gaps between them to 'other'."""
    spans = [(a, b, "compute") for k, *_, a, b in trace["events"] if k == "compute"]
    for tx in trace["transactions"]:
        if tx["lane"] == "service":
            times = [tx[k] for k in CLOCKS]
            require(all(type(t) is int for t in times) and sorted(times) == times, "bad ticket time")
            spans.extend(zip(times, times[1:], STAGES))
        else:
            require(tx["lane"] == "grant", "unknown writer lane")
    result = Counter(dict.fromkeys((*STAGES, "compute", "other"), 0))
    cursor = start
    for left, right, name in sorted(spans):
        if right <= start or left >= stop or left == right:
            continue
        left, right = max(left, start), min(right, stop)
        require(left >= cursor, "overlapping service spans")
        result["other"] += left - cursor
        result[name] += right - left
        cursor = right
    result["other"] += stop - cursor
    require(sum(result.values()) == stop - start, "incomplete partition")
    return result


def read_case(archive, spec):
    prefix = f"run-001/{spec['case']}/"
    t = json.loads(archive.read(prefix + "trace.json"))
    require(t["spec"] == spec and t["small"] is False, "wrong episode")
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(archive.read(prefix + "ledger.sqlite"))
        db.execute("PRAGMA query_only=ON")
        ends = replies(db, t)
    matching = spec["scenario"] not in {"unrelated", "delayed"}
    s = t["settled"]
    require(t["request"] <= s <= t["end"], "bad visibility")
    active = []
    for i, stamp, stopped in t["launches"]:
        require(matching and stopped is (stamp >= s), "inconsistent launch")
        if not stopped and stamp < s < ends[i]:
            active.append(i)
    require(len(active) <= 1, "overlapping launches")
    stop = ends[active[0]] if active else s
    starts = [a for _, i, *_, a, _ in t["events"] if i in active and a >= s]
    in_compute = any(k == "compute" and i in active and a <= s < b
                     for k, i, *_, a, b in t["events"])
    late = {i: end - t["request"] - spec["jobs"][i][2] for i, end in ends.items()}
    return dict(matching=matching, stages=partition(t, s, stop), end=stop, duration=stop - s,
                boundary=stop - min(starts, default=stop), compute=in_compute, late=late, replies=ends)


def recount():
    cases = [json.loads(line) for line in (ROOT / "cases.jsonl").read_text().splitlines()]
    require([s["case"] for s in cases] == [f"case-{n:03}" for n in range(350)], "incomplete registry")
    groups, inputs = defaultdict(dict), {}
    with ZipFile(ROOT / "raw.zip") as archive:
        require(len(set(archive.namelist())) == len(archive.namelist()), "repeated archive member")
        for spec in cases:
            key = spec["index"], spec["scenario"], spec["repeat"]
            rule = spec["rule"]
            common = spec["jobs"], spec["notice"], spec["changes"], spec["delay_ns"]
            require(inputs.setdefault(key[:2], common) == common and rule not in groups[key],
                    "unpaired or repeated input")
            try:
                groups[key][rule] = read_case(archive, spec)
            except (KeyError, ValueError, sqlite3.Error) as error:
                raise ValueError(f"{spec['case']}: {error}") from error
    require(groups.keys() == {(i, h, r) for i in (0, 6) for h in HISTORIES for r in range(5)},
            "missing schedule")
    totals = {rule: dict(cases=0, matching=0, blocked=0, duration_ns=0, stages_ns=Counter(),
                         losses=0, immediate=0, compute=0, boundary=0) for rule in RULES}
    for group in groups.values():
        require(group.keys() == RULES, "missing rule")
        baseline = group["wait"]["late"]
        for rule, row in group.items():
            require(row["late"].keys() == baseline.keys(), "different eligible customers")
            stats = totals[rule]
            stats["cases"] += 1
            stats["matching"] += row["matching"]
            stats["blocked"] += row["duration"] > 0
            stats["duration_ns"] += row["duration"]
            stats["stages_ns"].update(row["stages"])
            for i, late in row["late"].items():
                if baseline[i] <= 0 < late:
                    stats["losses"] += 1
                    if row["replies"][i] > row["end"] and late <= row["duration"]:
                        stats["immediate"] += 1
                        stats["compute"] += row["compute"]
                        stats["boundary"] += late <= row["boundary"]
    return totals


if __name__ == "__main__":
    print(json.dumps(recount(), sort_keys=True, indent=2))
