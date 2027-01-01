"""Independent recount from input transfers, stored reports and caller replies."""

from collections import Counter, defaultdict
from contextlib import closing
from fractions import Fraction
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
RULES = {"recheck", "cancel", "park"}
CUSTOMERS = "ABCDEF"
REGISTRY = "aa9f52ebafa93a5083b71e7c063bd620bc65b313d3bb078d4b89f70059534809"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_case(archive, spec, path):
    prefix = "run-001/" + spec["case"]
    trace = json.loads(archive.read(prefix + "/trace.json"))
    require(trace["spec"] == spec, "wrong case")
    jobs, revoked = spec["jobs"], set(spec["changes"])
    require(len(jobs) == len(CUSTOMERS), "incomplete queue")
    # The publisher settles all changes before the first release in this trial.
    authorized = {i for i, (group, _, _) in enumerate(jobs)
                  if "DATA" not in revoked and CUSTOMERS[i] not in revoked
                  and ({"V" + group, "D" + group} - revoked)}
    path.write_bytes(archive.read(prefix + "/ledger.sqlite"))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        require({s for s, in db.execute("SELECT job_id FROM jobs WHERE revoked=1")} == revoked,
                "wrong withdrawals")
        reports = {key: (target, stamp, payload) for key, target, stamp, payload in db.execute(
            "SELECT artifact_id,job_id,captured_at,payload FROM escrow_artifacts")}
        effects = {key: (target, artifact, stamp, payload)
                   for key, target, artifact, stamp, payload in db.execute(
                       "SELECT effect_id, job_id, artifact_id, created_at, payload "
                       "FROM effects JOIN escrow_effects USING(effect_id)")}
        require(len(effects) == db.execute("SELECT COUNT(*) FROM effects").fetchone()[0]
                and set(effects) == {f"q{i}" for i in authorized}, "wrong effects")
        denied_bytes = db.execute(
            "SELECT coalesce(sum(length(payload)),0) FROM escrow_artifacts "
            "LEFT JOIN escrow_effects USING(artifact_id) WHERE effect_id IS NULL").fetchone()[0]

    start, end = trace["request"], trace["end"]
    require(type(start) is int and type(end) is int and start < end, "bad request interval")
    transfers, captures, attempts, timely = {}, set(), set(), set()
    for kind, i, epoch, route, result, begin, finish in trace["events"]:
        if kind not in ("transfer", "capture", "commit"):
            continue
        require(type(i) is int and 0 <= i < 6 and type(epoch) is int and epoch >= 1
                and route in ("V", "D"), "bad report identity")
        require(type(begin) is int and type(finish) is int and start <= begin <= finish <= end,
                "bad call interval")
        key = f"q{i}-{epoch}"
        if kind == "transfer":
            if result == "sent":
                require(key not in transfers, "duplicate handoff")
                transfers[key] = route
            continue
        require(key in reports and transfers.get(key) == route, "report without matching input")
        target, captured, payload = reports[key]
        require(target == CUSTOMERS[i], "wrong customer")
        if kind == "capture":
            require(key not in captures and begin <= captured <= finish, "wrong capture")
            captures.add(key)
            continue
        require(key in captures and key not in attempts, "missing or repeated capture")
        attempts.add(key)
        group, _, due = jobs[i]
        allowed = i in authorized and route + group not in revoked
        require(result == ("committed" if allowed else "source_revoked"), "wrong decision")
        if allowed:
            job, artifact, stamp, stored = effects.pop(f"q{i}")
            require((job, artifact, stored) == (target, key, payload) and begin <= stamp <= finish,
                    "store and reply disagree")
            if finish - start <= due:
                timely.add(i)
    require(not effects and set(reports) == captures == attempts, "unmatched reply or capture")
    counts = Counter(cases=1, authorized=len(authorized), timely=len(timely), transfers=len(transfers),
                     first_sent=int("q0-1" in transfers), denied_bytes=denied_bytes)
    return counts, timely, end - start


def variation(histories):
    deviations = []
    for sample in histories.values():
        require(len(sample) == 6, "incomplete repeats")
        center = median(map(Fraction, sample))
        deviations.extend(abs(t - center) / center for t in sample)
    rank = ceil(Fraction(9 * len(deviations), 10))
    return ceil(sorted(deviations)[rank - 1] * 1_000_000)


def recount():
    data = (ROOT / "cases.jsonl").read_bytes()
    require(sha256(data).hexdigest() == REGISTRY, "registry changed")
    specs = [json.loads(line) for line in data.splitlines()]
    require(specs and len({s["case"] for s in specs}) == len(specs), "invalid registry")
    groups, inputs = defaultdict(dict), {}
    with ZipFile(ROOT / "raw.zip") as archive, TemporaryDirectory() as tmp:
        require(len(archive.namelist()) == len(set(archive.namelist())), "duplicate archive member")
        path = Path(tmp).resolve() / "store"
        for spec in specs:
            name, rep, rule = spec["scenario"], spec["repeat"], spec["rule"]
            same = {k: spec[k] for k in ("jobs", "phase", "changes", "notices")}
            require(inputs.setdefault(name, same) == same, "unmatched scenario")
            block = groups[name, rep]
            require(rule in RULES and rule not in block, "unknown or duplicate arm")
            try:
                block[rule] = read_case(archive, spec, path)
            except (KeyError, ValueError, sqlite3.Error) as error:
                raise ValueError(f"{spec['case']}: {error}") from error
    require(set(groups) == {(s, r) for s in inputs for r in range(6)}, "missing repeats")
    totals, walls = defaultdict(Counter), defaultdict(lambda: defaultdict(list))
    for (scenario, _), block in groups.items():
        require(set(block) == RULES, "missing arm")
        base = block["recheck"][1]
        for rule, (counts, timely, duration) in block.items():
            totals[rule].update(counts)
            totals[rule].update(gain=len(timely - base), loss=len(base - timely))
            walls[rule][scenario].append(duration)
    return dict(totals=totals, variation_ppm={r: variation(walls[r]) for r in RULES})


if __name__ == "__main__":
    print(json.dumps(recount(), sort_keys=True, indent=2))
