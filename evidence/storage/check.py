"""Independent recount of effective deliveries and storage timing from the archive."""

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
STORES = {"bind", "volume"}
HISTORIES = {"clear": [], "writing": ["VX"], "shared": ["DATA"]}
CLOCKS = ("arrival", "admit", "begin", "acquired", "executed", "committed", "closed", "released")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def costs(trace):
    start, end = trace["request"], trace["end"]
    cursor = trace["setup"]
    require(all(type(t) is int for t in (cursor, start, end)) and 0 < cursor < start < end,
            "bad request clock")
    calls = []
    for lane, events in (("service", trace["events"]), ("grant", trace["publisher"])):
        previous = start
        for kind, *_, begin, finish in events:
            require(type(begin) is int and type(finish) is int
                    and previous <= begin <= finish <= end, "bad caller clock")
            previous = finish
            if (lane == "service" and kind != "compute") or (lane == "grant" and kind == "revoke"):
                calls.append((begin, finish, lane))
    spans = [(cursor, start, "service")] * 11 + sorted(calls)
    totals = Counter(wall_ns=end - start, execute_ns=0, commit_ns=0)
    for i, (tx, (begin, finish, lane)) in enumerate(zip(trace["transactions"], spans, strict=True)):
        ticks = [tx[field] for field in CLOCKS]
        require(tx["lane"] == lane and type(tx["ticket"]) is int and tx["ticket"] == i
                and all(type(t) is int for t in ticks) and ticks == sorted(ticks)
                and max(begin, cursor) <= ticks[0] and ticks[-1] <= finish,
                "misordered transaction or mismatched caller")
        cursor = ticks[-1]
        if i >= 11:
            totals["execute_ns"] += tx["executed"] - tx["acquired"]
            totals["commit_ns"] += tx["committed"] - tx["executed"]
    return totals


def read_case(archive, spec, path):
    prefix = "run-001/" + spec["case"]
    trace = json.loads(archive.read(prefix + "/trace.json"))
    require(trace["spec"] == spec and trace["small"] is False, "wrong case")
    counts = costs(trace)
    path.write_bytes(archive.read(prefix + "/ledger.sqlite"))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        revoked = {s for s, in db.execute("SELECT job_id FROM jobs WHERE revoked=1")}
        require(revoked == set(spec["changes"]), "wrong grant history")
        rows = db.execute(
            "SELECT e.effect_id, e.job_id, a.artifact_id, e.payload, e.created_at "
            "FROM effects e JOIN escrow_effects x USING(effect_id) "
            "JOIN escrow_artifacts a ON a.artifact_id=x.artifact_id "
            "WHERE a.job_id=e.job_id AND a.payload=e.payload ORDER BY e.effect_id").fetchall()
        require(len(rows) == db.execute("SELECT count(*) FROM effects").fetchone()[0],
                "missing or changed escrow binding")

    # The only withdrawal that eliminates both routes here is loss of DATA.
    eligible = set() if "DATA" in revoked else set(range(6))
    delivered, timely = set(), set()
    by_id = {key: (target, artifact, stamp) for key, target, artifact, _, stamp in rows}
    require(len(by_id) == len(rows), "duplicate effect")
    for kind, i, epoch, route, result, begin, finish in trace["events"]:
        if kind != "commit":
            continue
        require(type(i) is int and i in eligible and i not in delivered
                and result == "committed", "unexpected release attempt")
        target, artifact, stamp = by_id.pop(f"q{i}")
        group, _, due = spec["jobs"][i]
        require(target == "ABCDEF"[i] and artifact == f"q{i}-{epoch}"
                and route in ("D", "V") and route + group not in revoked
                and begin <= stamp <= finish, "store and timed reply differ")
        delivered.add(i)
        if finish - trace["request"] <= due:
            timely.add(i)
    require(not by_id and delivered == eligible, "incomplete or forbidden delivery")
    counts.update(cases=1, authorized=len(delivered), timely=len(timely))
    return counts, timely, [row[:-1] for row in rows]


def variation(sample):
    require(len(sample) == 24, "wrong number of repeats")
    middle = median(map(Fraction, sample))
    distances = sorted(abs(t - middle) / middle for t in sample)
    return ceil(distances[ceil(Fraction(9 * len(sample), 10)) - 1] * 1_000_000)


def recount():
    specs = [json.loads(line) for line in (ROOT / "cases.jsonl").read_text().splitlines()]
    require(len(specs) == len({s["case"] for s in specs}) == 144, "invalid registry")
    groups, inputs = defaultdict(dict), {}
    with ZipFile(ROOT / "raw.zip") as archive, TemporaryDirectory() as tmp:
        require(len(archive.namelist()) == len(set(archive.namelist())), "duplicate archive member")
        path = Path(tmp).resolve() / "ledger.sqlite"
        for spec in specs:
            name, rep, store = spec["scenario"], spec["repeat"], spec["storage"]
            require(spec["rule"] == "park" and type(rep) is int and name in HISTORIES
                    and spec["changes"] == HISTORIES[name] and spec["jobs"] == specs[0]["jobs"],
                    "unexpected workload")
            inputs_for_case = (spec["phase"], spec["notices"])
            require(inputs.setdefault(name, inputs_for_case) == inputs_for_case, "unpaired barriers")
            block = groups[name, rep]
            require(store in STORES and store not in block, "duplicate or unknown storage")
            try:
                block[store] = read_case(archive, spec, path)
            except (ValueError, KeyError, sqlite3.Error) as error:
                raise ValueError(f"{spec['case']}: {error}") from error
    require(set(groups) == {(s, r) for s in HISTORIES for r in range(24)}, "missing paired block")
    totals, samples = defaultdict(Counter), defaultdict(list)
    for (name, _), block in groups.items():
        require(set(block) == STORES, "missing arm")
        _, baseline, expected = block["bind"]
        for store, (counts, timely, effects) in block.items():
            require(effects == expected, "paired effects or payloads differ")
            totals[store].update(counts)
            totals[store].update(gain=len(timely - baseline), loss=len(baseline - timely))
            samples[name, store].append(counts["wall_ns"])
    spread = {s: {k: variation(samples[s, k]) for k in STORES} for s in HISTORIES}
    return dict(totals=totals, variation_ppm=spread)


if __name__ == "__main__":
    print(json.dumps(recount(), sort_keys=True, indent=2))
