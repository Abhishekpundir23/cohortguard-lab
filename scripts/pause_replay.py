"""Analyze one paused tail on all frozen pending histories, with no live effects."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from cohortguard.deadline import check
from .drain_inputs import compact
from .drain_replay import _load
from .pause_oracle import oracle
from .pause_window import OPTIONS, PARTS, deletion, project, slot, timely, window
from .pending_inputs import RULES, registry
from .pending_replay import score, verify

SOURCE = Path(__file__).resolve().parents[1] / "evidence" / "pending"
ARCHIVE = "d3f981d45f2afd0cf0ae47c37d9068401d2ce687cdfd2b67feb529b0ea62c245"
FEES = (0, 100_000, 1_000_000, 5_000_000)


def inputs():
    """Re-derive every effect, timing, and initial pairing before pricing a move."""
    archive = SOURCE / "raw.zip"
    check(sha256(archive.read_bytes()).hexdigest() == ARCHIVE, "changed archive")
    cases = registry()
    check((SOURCE / "cases.jsonl").read_text() == "".join(map(compact, cases)), "registry drift")
    with TemporaryDirectory() as root, ZipFile(archive) as z:
        z.extractall(root)
        path = Path(root) / "run-001"
        rows, details = verify(path)
        check((SOURCE / "rows.jsonl").read_text() == "".join(map(compact, rows)), "row drift")
        check({**details, **score(rows)} == _load(SOURCE / "replay.json"), "replay drift")
        def key(r):
            return r["index"], r["scenario"], r["repeat"]

        waiting = {key(r): r for r in rows if r["rule"] == "wait"}
        for spec, row in zip(cases, rows, strict=True):
            ref = waiting[key(row)]
            check(ref["allowed"] == row["allowed"], "different grants")
            yield spec, row, ref, _load(path / row["case"] / "trace.json")


def evaluate(finishes, due, job, cuts, wait):
    """Keep null moves implicit, but test all charges and all alternatives."""
    ceiling = deletion(finishes, due, job, cuts, wait)
    original = timely(finishes, due)
    moves = {}
    for fee in FEES:
        best = slot(finishes, due, job, cuts, wait, fee)
        first = slot(finishes, due, job, cuts, wait, fee, first_only=True)
        check(best == oracle(finishes, due, job, cuts, wait, fee), "enumeration mismatch")
        for move in (best, first):
            new = timely(project(finishes, job, move, fee), due)
            check(not original & ~new and move[0] == new & ~original & wait
                  and not move[0] & ~ceiling, "unprotected move")
        check(not first[0] & ~best[0], "first move not covered")
        if best[0]:
            moves[str(fee)] = dict(restored=best[0], cut_ns=best[1], after=best[2],
                                   first_restored=first[0],
                                   finishes_ns=project(finishes, job, best, fee))
    return dict(deletion=ceiling, moves=moves)


def analyze(spec, row, ref, trace):
    w = window(trace)
    matching = spec["scenario"] not in ("unrelated", "delayed")
    check(not w or matching, "unexpected early dispatch")
    ends = row["finishes_ns"]
    due = [j[2] for j in spec["jobs"]]
    wait = ref["timely"]
    check(timely(ends, due) == row["timely"], "wrong measured reply")
    results = {}
    if w:
        check(ends[w["job"]] == w["end_ns"], "wrong blocked reply")
        results = {option: evaluate(ends, due, w["job"], cuts, wait)
                   for option, cuts in w["cuts_ns"].items()}
    return dict(case=spec["case"], rule=spec["rule"], scenario=spec["scenario"],
                wait_case=ref["case"], matching=matching, wait=wait, timely=row["timely"],
                lost=wait & ~row["timely"], due_ns=due, finishes_ns=ends,
                window=w, results=results)


def summarize(records):
    totals = {}
    detail = {}
    for rule in RULES:
        rows = [r for r in records if r["rule"] == rule]
        active = [r for r in rows if r["window"]]
        stages = Counter(dict.fromkeys(PARTS, 0))
        locations = Counter()
        flags = Counter()
        for r in active:
            w = r["window"]
            stages.update(w["stages_ns"])
            locations[w["location"]] += 1
            flags.update({k: int(v) for k, v in w["flags"].items()})
        duration = sum(r["window"]["duration_ns"] for r in active)
        check(sum(stages.values()) == duration, "incomplete partition")
        alternatives = {}
        for option in OPTIONS:
            values = [r["results"][option] for r in active]
            savings = {str(fee): Counter(restored=0, first_restored=0) for fee in FEES}
            for fee in map(str, FEES):
                for v in values:
                    move = v["moves"].get(fee, {})
                    savings[fee].update(restored=move.get("restored", 0).bit_count(),
                                        first_restored=move.get("first_restored", 0).bit_count())
            alternatives[option] = dict(deletion=sum(v["deletion"].bit_count() for v in values),
                                        savings=dict(savings))
        totals[rule] = dict(cases=len(rows), matching=sum(r["matching"] for r in rows),
                            blocked=len(active), duration_ns=duration, stages_ns=stages,
                            losses=sum(r["lost"].bit_count() for r in rows),
                            **{k: alternatives[k]["deletion"]
                               for k in ("immediate", "compute", "boundary")})
        detail[rule] = dict(location=locations, flags=flags, alternatives=alternatives)
    return dict(recount=totals, details=detail, fees_ns=FEES,
                oracle_checks=sum(v["blocked"] for v in totals.values()) * len(OPTIONS) * len(FEES),
                losses=[r["case"] for r in records if r["lost"]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=Path, required=True)
    parser.add_argument("--recount", type=Path, required=True)
    args = parser.parse_args()
    records = [analyze(*data) for data in inputs()]
    summary = summarize(records)
    check(summary["recount"] == _load(args.recount), "independent recount mismatch")
    with args.rows.open("x") as out:
        out.writelines(map(compact, records))
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
