"""Independent recount of delivery identity, timing and early replies from raw SQLite data."""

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
RULES = {"wait", "cancel", "eager", "slack", "guard"}
CUSTOMERS = "ABCDEF"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_case(archive, spec, path):
    prefix = f"run-001/{spec['case']}/"
    trace = json.loads(archive.read(prefix + "trace.json"))
    require(trace["spec"] == spec and trace.get("small", False) is False, "case mismatch")
    start, stop, settled = trace["request"], trace["end"], trace["settled"]
    require(all(type(t) is int for t in (start, stop, settled)) and 0 < start < stop
            and start <= settled, "bad service or publisher clock")

    jobs, changes = spec["jobs"], set(spec["changes"])
    require(len(jobs) == len(CUSTOMERS), "incomplete queue")
    # Every pre-settlement reply must be independent of the eventual withdrawal.
    eligible = {i for i, (group, _, _) in enumerate(jobs)
                if not changes.intersection((CUSTOMERS[i], "DATA"))
                and {"V" + group, "D" + group} - changes}
    path.write_bytes(archive.read(prefix + "ledger.sqlite"))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        require({name for name, in db.execute("SELECT job_id FROM jobs WHERE revoked=1")} == changes,
                "unexpected grant history")
        reports = {key: (target, epoch, worker, stamp, payload)
                   for key, target, epoch, worker, stamp, payload in db.execute(
                       "SELECT artifact_id,job_id,epoch,worker_id,captured_at,payload "
                       "FROM escrow_artifacts")}
        origins = defaultdict(set)
        for key, name in db.execute("SELECT artifact_id,source_job_id FROM escrow_sources"):
            origins[key].add(name)
        effects = {key: values for key, *values in db.execute(
            "SELECT effect_id,artifact_id,job_id,epoch,worker_id,created_at,payload "
            "FROM effects JOIN escrow_effects USING(effect_id)")}
        require(set(effects) == {f"q{i}" for i in eligible}
                and len(effects) == db.execute("SELECT COUNT(*) FROM effects").fetchone()[0],
                "missing or unauthorized effect")

    transfers, captured, attempted, timely = {}, set(), set(), set()
    previous, early = start, 0
    for kind, i, epoch, route, result, begin, finish in trace["events"]:
        if kind not in ("capture", "transfer", "commit"):
            continue
        require(type(i) is int and 0 <= i < 6 and type(epoch) is int and epoch > 0
                and route in ("D", "V"), "bad report identity")
        require(type(begin) is int and type(finish) is int and previous <= begin <= finish <= stop,
                "bad service clock")
        previous = finish
        key = f"q{i}-{epoch}"
        if kind == "transfer":
            if result == "sent":
                require(key not in transfers, "repeated handoff")
                transfers[key] = route
            continue
        require(key in reports and transfers.get(key) == route, "report without matching transfer")
        target, recorded_epoch, worker, stamp, payload = reports[key]
        group, _, due = jobs[i]
        require((target, recorded_epoch, worker) == (CUSTOMERS[i], epoch, f"slot-{i}")
                and origins[key] == {target, "DATA", route + group}, "wrong report binding")
        if kind == "capture":
            require(key not in captured and result == "captured" and begin <= stamp <= finish,
                    "wrong capture")
            captured.add(key)
            continue
        require(key in captured and key not in attempted, "missing or repeated capture")
        attempted.add(key)
        allowed = changes.isdisjoint(origins[key])
        require(result == ("committed" if allowed else "source_revoked"), "wrong release decision")
        if allowed:
            artifact, job, version, slot, created, stored = effects.pop(f"q{i}")
            require((artifact, job, version, slot, stored) == (key, target, epoch, worker, payload)
                    and begin <= created <= finish, "reply differs from stored effect")
            early += int(finish <= settled)
            if finish - start <= due:
                timely.add(i)
    require(not effects and set(reports) == captured == attempted, "unmatched reply or capture")
    return Counter(cases=1, authorized=len(eligible), timely=len(timely), early=early), timely, stop - start


def variation(samples):
    distances = []
    for walls in samples.values():
        require(len(walls) == 5, "missing repeats")
        center = median(walls)
        distances.extend(Fraction(abs(t - center), center) for t in walls)
    rank = ceil(Fraction(9 * len(distances), 10))
    return ceil(sorted(distances)[rank - 1] * 1_000_000)


def recount():
    specs = [json.loads(line) for line in (ROOT / "cases.jsonl").read_text().splitlines()]
    require(specs and len(specs) == len({s["case"] for s in specs}), "invalid registry")
    blocks, inputs = defaultdict(dict), {}
    with ZipFile(ROOT / "raw.zip") as archive, TemporaryDirectory() as tmp:
        require(len(archive.namelist()) == len(set(archive.namelist())), "duplicate archive member")
        path = Path(tmp).resolve() / "ledger.sqlite"
        for spec in specs:
            group = spec["index"], spec["scenario"]
            repeat, rule = spec["repeat"], spec["rule"]
            common = spec["jobs"], spec["changes"]
            require(inputs.setdefault(group, common) == common, "inconsistent episode")
            block = blocks[group, repeat]
            require(type(repeat) is int and rule in RULES and rule not in block, "invalid arm")
            try:
                block[rule] = read_case(archive, spec, path)
            except (ValueError, KeyError, sqlite3.Error) as error:
                raise ValueError(f"{spec['case']}: {error}") from error
    require(set(blocks) == {(g, r) for g in inputs for r in range(5)}, "incomplete trial")

    totals, samples = defaultdict(Counter), defaultdict(lambda: defaultdict(list))
    for (group, _), block in blocks.items():
        require(set(block) == RULES, "unmatched cases")
        base = block["wait"][1]
        for rule, (counts, hit, duration) in block.items():
            totals[rule].update(counts)
            totals[rule].update(gain=len(hit - base), loss=len(base - hit))
            samples[rule][group].append(duration)
    return dict(totals=totals, variation_ppm={rule: variation(samples[rule]) for rule in RULES})


if __name__ == "__main__":
    print(json.dumps(recount(), sort_keys=True, indent=2))
