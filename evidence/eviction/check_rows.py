"""Recount stored scores and cross-check diagnostic traces without project imports."""

from collections import Counter
import gzip
from itertools import product
import json
from pathlib import Path
from zipfile import ZipFile


ACTIONS = ("mix0", "mix1", "clean0", "clean1")
HISTORIES = (["B", "D"], ["D", "A"])
EVENTS = (None,) + tuple([s, t] for t in (18, 21, 23) for s in "ABCD")
EXAMPLES = {
    "share": (19, (("A", 1, 25), ("B", 1, 26))),
    "reset": (22, (("A", 1, 25), ("A", 1, 27), ("B", 1, 29))),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def key(row):
    focus = row["focus_deadline"]
    jobs = tuple(map(tuple, row["jobs"]))
    require(type(focus) is int and focus in (19, 22) and len(jobs) in (2, 3), "wrong queue")
    require({job[0] for job in jobs} == {"A", "B"}, "missing home")
    last = 22
    for _, work, deadline in jobs:
        require(type(work) is int and work in (1, 2), "invalid work")
        require(type(deadline) is int and last <= deadline <= 29, "invalid EDF order or deadline")
        last = deadline
    return focus, jobs


def count_pair(row, jobs, totals):
    scores, choices = row["scores"], row["choices"]
    require(len(scores) == 2 and all(set(table) == set(ACTIONS) for table in scores), "missing action")
    require(all(len(v) == 13 and all(type(n) is int and 2 <= n <= 3 + len(jobs) for n in v)
                for table in scores for v in table.values()), "invalid score")
    require(all(len(pair) == 2 and all(a in ACTIONS for a in pair) for pair in choices.values()),
            "invalid action pair")
    require(choices["one_bit"] == choices["informed"], "one-bit comparator differs")
    # No scores from the last four branches enter selection, even for ties.
    first = "mix1" if jobs[0][0] == "A" else "mix0"
    order = (first, *ACTIONS)
    ranks = [{a: sum(table[a][:9]) for a in ACTIONS} for table in scores]
    best = [{a for a in ACTIONS if r[a] == max(r.values())} for r in ranks]
    common = max(order, key=lambda a: ranks[0][a] + ranks[1][a])
    require(choices["informed"] == [max(order, key=r.get) for r in ranks], "wrong informed choice")
    require(choices["restricted"] == [common, common], "wrong common choice")
    disjoint = best[0].isdisjoint(best[1])
    totals["pairs"] += 1
    totals["disjoint_optima"] += disjoint
    totals["both_strict_switch"] += disjoint and len(best[0]) == len(best[1]) == 1
    for table, pick in zip(scores, choices["informed"], strict=True):
        for i, (left, right) in enumerate(zip(table[pick], table[common], strict=True)):
            cell = totals["modeled" if i < 9 else "shifted"]
            cell["informed"] += left
            cell["restricted"] += right
            cell["wins" if left > right else "losses" if left < right else "ties"] += 1


def check_traces(path, examples):
    remaining = set(product(EXAMPLES, range(2), ACTIONS, range(13)))
    result = Counter()
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read("run-001/manifest.json"))
        require(manifest["state_kib"] == 4096, "wrong diagnostic payload size")
        traces = Counter(p for p in archive.namelist() if p.endswith("/trace.json"))
        for spec in manifest["cases"]:
            name, family, action = spec["case"], spec["family"], spec["action"]
            history, event = HISTORIES.index(spec["old"]), EVENTS.index(spec["change"])
            require(key(spec) == EXAMPLES[family] and spec["names"] == list("ABCD"), "wrong diagnostic")
            remaining.remove((family, history, action, event))
            member = f"run-001/{name}/trace.json"
            require(traces.pop(member) == 1, "missing or duplicate trace")
            trace = json.loads(archive.read(member))
            require(trace["case"] == name and trace["change"] == spec["change"], "wrong trace")
            reports = trace["reports"]
            deadlines = [4, 12, spec["focus_deadline"], *(j[2] for j in spec["jobs"])]
            credits = 0
            for report, deadline in zip(reports, deadlines, strict=True):
                ack = report["ack"]
                require(report["deadline"] == deadline and (ack is None or type(ack) is int),
                        "wrong deadline or acknowledgment")
                timely = ack is not None and ack <= deadline
                require(report["credited"] is timely, "inconsistent credit")
                credits += timely
            require(credits == examples[family][history][action][event], f"score mismatch in {name}")
            result.update(cases=1, credited=credits)
    require(not remaining and not traces, "incomplete diagnostic grid or extra trace")
    return result


def recount(folder):
    totals = {n: dict(pairs=0, disjoint_optima=0, both_strict_switch=0,
                      modeled=Counter(), shifted=Counter()) for n in (2, 3)}
    examples, seen = {}, set()
    with gzip.open(folder / "rows.jsonl.gz", "rt", encoding="utf-8") as rows:
        for line in rows:
            row = json.loads(line)
            queue = key(row)
            require(queue not in seen, "duplicate queue")
            seen.add(queue)
            jobs = queue[1]
            count_pair(row, jobs, totals[len(jobs)])
            for family, diagnostic in EXAMPLES.items():
                if queue == diagnostic:
                    examples[family] = row["scores"]
    # With both homes present there are 2 or 6 orders, 2^n work vectors,
    # 36 or 120 nondecreasing deadline vectors and two focus deadlines.
    require([totals[n]["pairs"] for n in (2, 3)] == [576, 11520], "incomplete queue grid")
    return dict(by_length=totals, diagnostics=check_traces(folder / "raw.zip", examples))


if __name__ == "__main__":
    print(json.dumps(recount(Path(__file__).parent), indent=2, sort_keys=True))
