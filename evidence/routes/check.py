"""Recount customer deliveries from archived replies and store effects only."""

from collections import Counter, defaultdict
from contextlib import closing
from fractions import Fraction
import json
from math import ceil
from pathlib import Path
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
RULES = {"cheap", "reactive", "split", "spare", "count", "preserve"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read_case(archive, spec, path):
    prefix = "run-001/" + spec["case"]
    trace = json.loads(archive.read(prefix + "/trace.json"))
    require(trace["spec"] == spec and trace["small"] is False, "case or size mismatch")
    jobs, changes = spec["jobs"], set(spec["changes"])
    authorized = {i for i, (group, _, _) in enumerate(jobs)
                  if "DATA" not in changes and "ABCDEF"[i] not in changes
                  and ({"V" + group, "D" + group} - changes)}

    path.write_bytes(archive.read(prefix + "/ledger.sqlite"))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        rows = db.execute("SELECT effect_id, job_id, artifact_id, created_at "
                          "FROM effects JOIN escrow_effects USING(effect_id)").fetchall()
        count, = db.execute("SELECT count(*) FROM effects").fetchone()
    effects = {key: (target, artifact, stamp) for key, target, artifact, stamp in rows}
    require(len(effects) == len(rows) == count and set(effects) ==
            {f"q{i}" for i in authorized}, "unexpected or missing effects")

    events, start = trace["events"], trace["request"]
    require(events[0][0] == "grants" and events[-1][0] == "attempt", "incomplete request")
    times = [events[0][-1], start, *(e[-1] for e in events[1:])]
    require(all(type(t) is int for t in times) and times == sorted(times)
            and times[-1] > start, "bad request clock")
    require([e[1] for e in events if e[0] == "revoke"] == spec["changes"],
            "withdrawal mismatch")
    timely, attempted = set(), set()
    for previous, event in zip(events, events[1:]):
        if event[0] != "attempt":
            continue
        _, i, kind, route, reason, response = event
        require(type(i) is int and 0 <= i < 6 and route in ("D", "V")
                and previous[:-1] == ["validate", i, kind, route], "invalid attempt")
        attempted.add(i)
        group, _, deadline = jobs[i]
        allowed = i in authorized and route + group not in changes
        require(reason == ("committed" if allowed else "source_revoked"), "wrong outcome")
        if allowed:
            target, artifact, stamp = effects.pop(f"q{i}")
            require(target == "ABCDEF"[i] and artifact == f"q{i}-{kind}"
                    and previous[-1] <= stamp <= response, "effect or reply time mismatch")
            if response - start <= deadline:
                timely.add(i)
    require(attempted == set(range(6)) and not effects, "missing replies")
    return len(authorized), timely, times[-1] - start


def recount():
    specs = [json.loads(line) for line in (ROOT / "cases.jsonl").read_text().splitlines()]
    require(len(specs) == len({s["case"] for s in specs}) == 168, "invalid registry")
    blocks, unchanged = defaultdict(dict), defaultdict(list)
    with ZipFile(ROOT / "raw.zip") as archive, TemporaryDirectory() as tmp:
        for spec in specs:
            case = spec["case"]
            key = spec["index"], spec["block"]
            rule = spec["rule"]
            require(rule in RULES and rule not in blocks[key], "duplicate or unknown rule")
            try:
                authorized, timely, wall = read_case(archive, spec, Path(tmp).resolve() / "store")
            except (KeyError, ValueError, sqlite3.Error) as error:
                raise ValueError(f"{case}: {error}") from error
            blocks[key][rule] = (spec["changes"], spec["jobs"], authorized, timely)
            if not spec["changes"]:
                unchanged[spec["index"], rule].append(wall)

    totals = defaultdict(lambda: defaultdict(Counter))
    for block in blocks.values():
        require(set(block) == RULES, "unmatched block")
        changes, jobs, n, base = block["reactive"]
        group = ("unchanged" if not changes else
                 "single" if len(changes) == 1 and "DATA" not in changes else "stress")
        for rule, (history, queue, count, actual) in block.items():
            require((history, queue, count) == (changes, jobs, n), "unpaired cases")
            totals[group][rule].update(cases=1, authorized=n, timely=len(actual),
                                       gain=len(actual - base), loss=len(base - actual))

    deviations = []
    require(len(unchanged) == 12, "missing unchanged group")
    for sample in unchanged.values():
        require(len(sample) == 5, "missing repeat")
        middle = median(sample)
        deviations.extend(Fraction(abs(t - middle), middle) for t in sample)
    p90 = sorted(deviations)[53]  # nearest rank, 90% of 60
    return dict(totals=totals, p90_ppm=ceil(p90 * 1_000_000))


if __name__ == "__main__":
    print(json.dumps(recount(), sort_keys=True, indent=2))
