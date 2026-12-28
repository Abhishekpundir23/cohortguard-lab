"""Bind selected ledgers to the logical grid and decompose matched outcomes."""

from collections import Counter
import gzip
import json
from pathlib import Path
from zipfile import ZipFile

from check_rows import HISTORIES, RULES, protected, require, unique


def compare(directory):
    def load(name):
        return json.loads((directory / name).read_bytes(), object_pairs_hook=unique)

    screen, recount = load("summary.json"), load("recount.json")
    require(screen["selected"] == recount["selected"], "witness disagreement")
    for name in RULES:
        for key, count in recount["totals"][name].items():
            require(screen["totals"][name][key] == count, "total disagreement")

    jobs = [json.loads(line)["jobs"] for line in (directory / "bursts.jsonl").read_text().splitlines()[:1024]]
    diagnostics = {}
    with ZipFile(directory / "raw.zip") as archive:
        manifest = json.loads(archive.read("run-001/manifest.json"), object_pairs_hook=unique)
        for case in manifest["cases"]:
            witness = recount["selected"][case["family"]]
            i = witness["index"]
            e = witness["event"] if case["changes"] else 0
            require(case["index"] == i and case["jobs"] == jobs[i], "wrong diagnostic burst")
            require(case["changes"] == [list(pair) for pair in HISTORIES[e].items()], "wrong changes")
            key = i, e, case["rule"]
            require(key not in diagnostics, "duplicate witness")
            path = "run-001/" + case["case"] + "/trace.json"
            diagnostics[key] = json.loads(archive.read(path), object_pairs_hook=unique)
    required = {(v["index"], e, rule) for v in recount["selected"].values()
                for e in (0, v["event"]) for rule in RULES}
    require(required == diagnostics.keys(), "missing or extra witness")

    counts = Counter()
    groups = {g: Counter() for g in screen["groups"]}
    with gzip.open(directory / "rows.jsonl.gz", "rt", encoding="utf-8") as rows:
        for line in rows:
            row = json.loads(line, object_pairs_hook=unique)
            i, e, runs = row["index"], row["event"], row["runs"]
            for rule in RULES:
                key = i, e, rule
                if key in diagnostics:
                    require(diagnostics.pop(key) == runs[rule], "logical and SQLite traces differ")
                    counts["matched_traces"] += 1
            require(runs["immediate"] == runs["edf"], "unexpected priority divergence")
            counts["matched_immediate_edf"] += 1
            due = [job[3] for job in jobs[i]]
            a, m = ({k for k, t in enumerate(runs[name]["ack"]) if t is not None and t <= due[k]}
                    for name in ("anchor", "moore"))
            promised = protected(jobs[i], HISTORIES[e])
            require(promised <= a, "lost commitment")
            group = "unchanged" if not e else "single" if e <= 4 else "double" if e <= 6 else "target"
            values = dict(cases=1, anchor=len(a), moore=len(m), missed=len(promised - m),
                          gained_protected=len((a - m) & promised), gained_other=len((a - m) - promised),
                          lost=len(m - a), same_count_swap=int(len(a) == len(m) and a != m),
                          net=len(a) - len(m))
            groups[group].update(values)
            counts.update(values)
    require(not diagnostics, "unmatched trace")
    for group, tally in groups.items():
        for rule in ("anchor", "moore"):
            require(tally[rule] == screen["groups"][group][rule]["timely"], "group mismatch")
    return dict(groups=groups, totals=counts)


if __name__ == "__main__":
    print(json.dumps(compare(Path(__file__).resolve().parent), indent=2, sort_keys=True))
