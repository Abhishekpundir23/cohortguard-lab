"""Bind ledger examples to the screen. Compare fees, saved time and fixed IDs."""

from collections import Counter
import gzip
import json
from pathlib import Path
from zipfile import ZipFile

from check_rows import HISTORIES, RULES, TARGETS, replay, require, unique


def order(trace):
    return "".join(TARGETS[i].lower() if retry else TARGETS[i]
                   for i, retry, start, end, outcome in trace["actions"])


def diagnostics(directory, selected):
    cases = {}
    with ZipFile(directory / "raw.zip") as archive:
        manifest = json.loads(archive.read("run-001/manifest.json"), object_pairs_hook=unique)
        for spec in manifest["cases"]:
            target = selected[spec["family"]]
            event = target["event"]
            require({s: 4*t for s, t in spec["changes"]} == HISTORIES[event], "wrong event")
            key = spec["index"], event, spec["profile"], spec["rule"]
            require(spec["index"] == target["index"] and key not in cases, "wrong or duplicate case")
            trace = json.loads(archive.read("run-001/" + spec["case"] + "/trace.json"), object_pairs_hook=unique)
            cases[key] = order(trace)
    wanted = {(s["index"], s["event"], profile, r) for s in selected.values()
              for profile in ("exact", s["profile"]) for r in RULES}
    require(wanted == cases.keys(), "incomplete case set")
    return cases


def compare(directory):
    summary, recount = (json.loads((directory / f"{name}.json").read_bytes(), object_pairs_hook=unique)
                        for name in ("summary", "recount"))
    require(summary["selected"] == recount["selected"], "selection mismatch")
    for rule in RULES:
        for k, value in recount["totals"][rule].items():
            require(summary["totals"][rule][k] == value, "recount mismatch")
    cases = diagnostics(directory, recount["selected"])
    old = directory.parent / "drain"
    jobs = [json.loads(line)["jobs"] for line in (old / "bursts.jsonl").read_text().splitlines()[:1024]]
    checks = Counter()
    groups = {name: Counter() for name in ("exact", "plan", "store", "retry")}
    examples = {}
    with gzip.open(old / "rows.jsonl.gz", "rt") as previous, gzip.open(directory / "rows.jsonl.gz", "rt") as rows:
        for line in rows:
            row = json.loads(line)
            i, event, p, runs = row["index"], row["event"], row["profile"], row["runs"]
            if p == "exact":
                prior = json.loads(next(previous))
                require((prior["index"], prior["event"]) == (i, event), "wrong prior input")
                for name in ("anchor", "drain", "guard", "moore"):
                    require(order(prior["runs"][name]) == runs[name], "uncharged order changed")
                    checks["previous_orders"] += 1
            if cases:
                for rule in RULES:
                    key = i, event, p, rule
                    if key in cases:
                        require(cases.pop(key) == runs[rule], "diagnostic order changed")
                        checks["ledger_orders"] += 1

            label = p if p in ("exact", "plan") else ("store" if p[0] == "s" else "retry")
            ids = {k for k in range(6) if row["protected"] & (1 << k)}
            m, b = [replay(runs[name], jobs[i], HISTORIES[event], p, ids, row["floor"], Counter())[0]
                    for name in ("margin", "priced")]
            plus, minus = m - b, b - m
            more, less = len(plus & ids), len(minus & ids)
            groups[label].update(cases=1, different_orders=int(runs["margin"] != runs["priced"]),
                                 recovered=more, displaced=less, added=len(plus), lost=len(minus),
                                 better=int(more > less), worse=int(more < less),
                                 feasible=int(row["floor"] == 0),
                                 misses_when_feasible=len(ids - m) if not row["floor"] else 0)
            if label in ("store", "retry") and more != less:
                examples.setdefault(label + ("_gain" if more > less else "_loss"),
                                    dict(index=i, event=event, profile=p, gained=sorted(plus & ids),
                                         lost=sorted(minus & ids), margin=runs["margin"], priced=runs["priced"]))
        require(not cases and not previous.read(1), "unmatched evidence")
    for label, values in groups.items():
        profiles = [v for p, v in summary["profiles"].items()
                    if (p if p in ("exact", "plan") else ("store" if p[0] == "s" else "retry")) == label]
        require(values["recovered"] - values["displaced"] ==
                sum(v["priced"]["missed"] - v["margin"]["missed"] for v in profiles), "bad promise delta")
        require(values["added"] - values["lost"] ==
                sum(v["margin"]["timely"] - v["priced"]["timely"] for v in profiles), "bad timely delta")
    return dict(checks=checks, groups=groups, examples=examples)


if __name__ == "__main__":
    print(json.dumps(compare(Path(__file__).resolve().parent), indent=2, sort_keys=True))
