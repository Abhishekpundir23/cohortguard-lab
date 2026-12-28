"""Recount the frozen three-worker grid and diagnostic, without project imports."""

from collections import Counter
import gzip
from itertools import combinations_with_replacement, product
import json
from pathlib import Path
from zipfile import ZipFile


HOMES = "ABE"
NAMES = HOMES + "C"
ACTIONS = ("mix0", "mix1", "mix2", "clean0", "clean1", "clean2")
HISTORIES = (list("BEA"), list("EAB"))
EVENTS = (None,) + tuple([s, t] for t in (26, 29, 31) for s in NAMES)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def grid():
    for length in (3, 4):
        for order in product(HOMES, repeat=length):
            if len(set(order)) != 3:
                continue
            for work in product((1, 2) if length == 3 else (1,), repeat=length):
                for deadlines in combinations_with_replacement(range(30, 38), length):
                    for focus in (27, 30):
                        yield focus, tuple(zip(order, work, deadlines))


def key(row):
    jobs = tuple(map(tuple, row["jobs"]))
    require(type(row["focus_deadline"]) is int and all(type(w) is type(d) is int for _, w, d in jobs),
            "expected integer deadlines and pass counts")
    return row["focus_deadline"], jobs


def extrema(totals, rule, values):
    totals[rule + "_shifted_min"] += min(values)
    totals[rule + "_shifted_max"] += max(values)


def count_pair(row, jobs, totals):
    scores, choices = row["scores"], row["choices"]
    require(len(scores) == 2 and all(set(table) == set(ACTIONS) for table in scores), "missing action")
    require(all(len(v) == 13 and all(type(n) is int and 3 <= n <= 4 + len(jobs) for n in v)
                for table in scores for v in table.values()), "invalid score")
    require(all(len(pair) == 2 and all(a in ACTIONS for a in pair) for pair in choices.values()),
            "invalid action pair")
    sources = [s for s, _, _ in jobs]
    order = sorted(ACTIONS, key=lambda a: (a.startswith("clean"),
                                           -sources.index(HOMES[int(a[-1])]), int(a[-1])))

    def winners(values):
        top = max(values.values())
        return [a for a in order if values[a] == top]

    ranks = [{a: sum(table[a][:9]) for a in ACTIONS} for table in scores]
    best = [winners(r) for r in ranks]
    combined = {a: ranks[0][a] + ranks[1][a] for a in ACTIONS}
    shared = winners(combined)
    common = shared[0]
    require(choices["informed"] == [b[0] for b in best], "wrong informed choice")
    require(choices["restricted"] == [common, common], "wrong common choice")
    gain = sum(max(r.values()) for r in ranks) - combined[common]
    disjoint = set(best[0]).isdisjoint(best[1])
    strict = disjoint and len(best[0]) == len(best[1]) == 1
    require((gain > 0) == disjoint, "inconsistent modeled gain")
    totals["pairs"] += 1
    totals["disjoint_optima"] += disjoint
    totals["both_strict_switch"] += strict
    # A common rule must use the same tie choice under both rotations.
    extrema(totals, "restricted", [sum(sum(table[a][9:]) for table in scores) for a in shared])
    for table, options in zip(scores, best, strict=True):
        extrema(totals, "informed", [sum(table[a][9:]) for a in options])
        for i, (left, right) in enumerate(zip(table[options[0]], table[common], strict=True)):
            cell = totals["modeled" if i < 9 else "shifted"]
            cell["informed"] += left
            cell["restricted"] += right
            cell["wins" if left > right else "losses" if left < right else "ties"] += 1
    return strict, gain


def check_traces(path, selected):
    remaining = set(product(range(2), ACTIONS, range(13)))
    result = Counter()
    focus, jobs = key(selected)
    recipes = [("A", 1, 4), ("B", 1, 11), ("E", 1, 18), ("C", 1, focus), *jobs]
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read("run-001/manifest.json"))
        require(manifest["state_kib"] == 4096, "wrong diagnostic payload size")
        traces = Counter(p for p in archive.namelist() if p.endswith("/trace.json"))
        for spec in manifest["cases"]:
            name, action = spec["case"], spec["action"]
            history, event = HISTORIES.index(spec["old"]), EVENTS.index(spec["change"])
            require(spec["family"] == "ring" and key(spec) == (focus, jobs)
                    and spec["names"] == list(NAMES), "wrong diagnostic")
            remaining.remove((history, action, event))
            member = f"run-001/{name}/trace.json"
            require(traces.pop(member) == 1, "missing or duplicate trace")
            trace = json.loads(archive.read(member))
            require(trace["case"] == name and trace["change"] == spec["change"], "wrong trace")
            credits = 0
            for report, recipe in zip(trace["reports"], recipes, strict=True):
                ack = report["ack"]
                require((report["source"], report["work"], report["deadline"]) == recipe
                        and (ack is None or type(ack) is int), "wrong offer or acknowledgment")
                timely = ack is not None and ack <= recipe[2]
                require(report["credited"] is timely, "inconsistent credit")
                credits += timely
            require(credits == selected["scores"][history][action][event], f"score mismatch in {name}")
            result.update(cases=1, credited=credits)
    require(not remaining and not traces, "incomplete diagnostic grid or extra trace")
    return result


def recount(folder):
    totals = {n: Counter(modeled=Counter(), shifted=Counter()) for n in (3, 4)}
    priority, selected = None, None
    with gzip.open(folder / "rows.jsonl.gz", "rt", encoding="utf-8") as rows:
        for i, (queue, line) in enumerate(zip(grid(), rows, strict=True), 1):
            row = json.loads(line)
            require(key(row) == queue, f"wrong order or queue at row {i}")
            jobs = queue[1]
            rank = count_pair(row, jobs, totals[len(jobs)])
            # Prefer strict switches, then highest gain. Keep the earliest tie.
            if len(jobs) == 3 and (priority is None or rank > priority):
                priority, selected = rank, row
    require([totals[n]["pairs"] for n in (3, 4)] == [11520, 23760], "incomplete grid")
    return dict(by_length=totals, diagnostics=check_traces(folder / "raw.zip", selected),
                selected=dict(focus_deadline=selected["focus_deadline"], jobs=selected["jobs"],
                              strict=priority[0], gain=priority[1]))


if __name__ == "__main__":
    print(json.dumps(recount(Path(__file__).parent), indent=2, sort_keys=True))
