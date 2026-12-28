"""Check report identities, policy choices and selected traces without project imports."""

from collections import Counter
import gzip
import hashlib
from itertools import product
import json
from pathlib import Path
from zipfile import ZipFile


NAMES = "ABEC"
HISTORIES = (list("BEA"), list("EAB"))
ACTIONS = ("mix0", "mix1", "mix2", "clean0", "clean1", "clean2")
EVENTS = (None,) + tuple([s, t] for t in range(25, 46) for s in NAMES)
PROFILES = ("nominal", "slower")
RING = [i for i, event in enumerate(EVENTS) if event is None or event[1] in (26, 29)]
INPUT_DIGEST = "504d99b9629ceec768c3fc401c83d28134606db5a073c4d99b4e057b81884d71"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_choices(row):
    """Recover all primary choices from nominal masks. Prefer next use on ties."""
    jobs, scores, choices = row["jobs"], row["scores"], row["choices"]
    require(set(scores) == set(PROFILES), "wrong service profiles")
    for pair in scores.values():
        require(len(pair) == 2 and all(set(t) == set(ACTIONS) for t in pair), "incomplete actions")
        for table in pair:
            for masks in table.values():
                require(len(masks) == len(EVENTS) and all(
                    type(m) is int and 0 <= m < 1 << (4 + len(jobs)) and m & 7 == 7
                    for m in masks), "wrong report masks")
    require(all(len(pair) == 2 and all(a in ACTIONS for a in pair) for pair in choices.values()),
            "wrong action pair")
    sources = [s for s, _, _ in jobs]
    order = sorted(ACTIONS, key=lambda a: (a.startswith("clean"),
                                           -sources.index(NAMES[int(a[-1])]), int(a[-1])))
    ref = order[0]
    work = {s: sum(w for source, w, _ in jobs if source == s) for s in NAMES[:3]}
    least = min(order[:3], key=lambda a: work[NAMES[int(a[-1])]])
    require(choices["next_use"] == [ref, ref] and choices["most_work"] == [least, least],
            "wrong home preference")
    joint = Counter()
    allowed = set(ACTIONS)
    for h, table in enumerate(scores["nominal"]):
        totals = {a: sum(m.bit_count() for m in table[a]) for a in order}
        covers = [a for a in order if all((x | y) == x for x, y in zip(table[a], table[ref]))]
        counts = [a for a in order if all(x.bit_count() >= y.bit_count()
                                          for x, y in zip(table[a], table[ref]))]
        for key, options in (("cover", covers), ("counts", counts), ("total", order)):
            require(choices[key][h] == max(options, key=totals.get), f"wrong {key} choice")
        ring = max(order, key=lambda a: sum(table[a][i].bit_count() for i in RING))
        require(choices["ring"][h] == ring, "wrong nine-branch choice")
        allowed.intersection_update(covers)
        joint.update(totals)
    common = max((a for a in order if a in allowed), key=joint.get)
    require(choices["common"] == [common, common], "wrong common choice")


def count(row, totals):
    choices = row["choices"]
    for profile, pair in row["scores"].items():
        for h, table in enumerate(pair):
            baseline = table[choices["next_use"][h]]
            for rule, picks in choices.items():
                cell = totals[profile].setdefault(rule, Counter(
                    timely=0, added=0, lost=0, equal_count_swaps=0, changed_placements=0,
                    unchanged_timely=0, unchanged_added=0, unchanged_lost=0))
                cell["changed_placements"] += picks[h] != choices["next_use"][h]
                for i, (actual, ref) in enumerate(zip(table[picks[h]], baseline, strict=True)):
                    added, lost = (actual & ~ref).bit_count(), (ref & ~actual).bit_count()
                    cell["timely"] += actual.bit_count()
                    cell["added"] += added
                    cell["lost"] += lost
                    cell["equal_count_swaps"] += added == lost and lost > 0
                    if not i:
                        cell["unchanged_timely"] += actual.bit_count()
                        cell["unchanged_added"] += added
                        cell["unchanged_lost"] += lost


def select(rows):
    """Reapply the diagnostic priorities without consulting the archived manifest."""
    used, selected = set(), {}
    for role, rule, profile, fallback in (("gain", "cover", "nominal", ["A", 26]),
                                          ("swap", "counts", "nominal", ["C", 31]),
                                          ("drift", "cover", "slower", ["B", 37])):
        def candidates():
            for row in rows:
                if row["index"] in used:
                    continue
                for h, table in enumerate(row["scores"][profile]):
                    actual = table[row["choices"][rule][h]]
                    ref = table[row["choices"]["next_use"][h]]
                    for e in range(1, len(EVENTS)):
                        difference = actual[e] & ~ref[e] if role == "gain" else ref[e] & ~actual[e]
                        if difference:
                            yield row, h, e, False
        first = next(row for row in rows if row["index"] not in used)
        row, h, e, substituted = next(candidates(), (first, 0, EVENTS.index(fallback), True))
        used.add(row["index"])
        selected[role] = dict(index=row["index"], history=h, change=EVENTS[e], fallback=substituted)
    return selected


def check_traces(path, rows, selected):
    remaining = set(product(selected, PROFILES, range(2), ACTIONS, (False, True)))
    result = Counter()
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read("run-001/manifest.json"))
        require(manifest["state_kib"] == 4096, "wrong payload size")
        traces = Counter(p for p in archive.namelist() if p.endswith("/trace.json"))
        for spec in manifest["cases"]:
            role, action, profile = spec["family"], spec["action"], spec["profile"]
            h, event = HISTORIES.index(spec["old"]), EVENTS.index(spec["change"])
            remaining.remove((role, profile, h, action, event != 0))
            picked = selected[role]
            require(not event or spec["change"] == picked["change"], "wrong diagnostic event")
            row = rows[picked["index"]]
            jobs = [j.copy() for j in row["jobs"]]
            if profile == "slower":
                jobs[0][1] += 1
            require(spec["index"] == row["index"] and spec["jobs"] == jobs
                    and spec["focus_deadline"] == row["focus_deadline"]
                    and spec["names"] == list(NAMES), "wrong diagnostic queue")
            member = f"run-001/{spec['case']}/trace.json"
            require(traces.pop(member) == 1, "missing or duplicate trace")
            trace = json.loads(archive.read(member))
            require(trace["case"] == spec["case"] and trace["change"] == spec["change"], "wrong trace")
            recipes = [(f"warm{i}", s, 1, 4 + 7 * i) for i, s in enumerate(NAMES[:3])]
            recipes.append(("focus", "C", 1, row["focus_deadline"]))
            recipes.extend((f"q{i}", *job) for i, job in enumerate(jobs))
            mask = 0
            for i, (report, recipe) in enumerate(zip(trace["reports"], recipes, strict=True)):
                ack = report["ack"]
                require((report["task"], report["source"], report["work"], report["deadline"]) == recipe
                        and (ack is None or type(ack) is int), "wrong offer or acknowledgment")
                timely = ack is not None and ack <= recipe[3]
                require(report["credited"] is timely, "inconsistent credit")
                mask |= timely << i
            require(mask == row["scores"][profile][h][action][event], f"wrong report set in {member}")
            result.update(cases=1, timely=mask.bit_count())
    require(not remaining and not traces, "missing case or extra trace")
    return result


def recount(folder):
    totals = {profile: {} for profile in PROFILES}
    rows = []
    inputs_path = folder / "queues.jsonl"
    require(hashlib.sha256(inputs_path.read_bytes()).hexdigest() == INPUT_DIGEST, "queue file changed")
    with inputs_path.open() as inputs, gzip.open(folder / "rows.jsonl.gz", "rt") as saved:
        for index, (source, line) in enumerate(zip(inputs, saved, strict=True)):
            queue, row = json.loads(source), json.loads(line)
            require(row["index"] == index and all(row[k] == v for k, v in queue.items()),
                    f"input mismatch at index {index}")
            verify_choices(row)
            count(row, totals)
            rows.append(row)
    require(len(rows) == 1024, "incomplete input set")
    selected = select(rows)
    return dict(queues=len(rows), totals=totals, selected=selected,
                diagnostics=check_traces(folder / "raw.zip", rows, selected))


if __name__ == "__main__":
    print(json.dumps(recount(Path(__file__).parent), indent=2, sort_keys=True))
