"""Independently recount recorded deadline masks, decisions and selected traces."""

from collections import Counter
import gzip
import hashlib
from itertools import product
import json
from pathlib import Path
from zipfile import ZipFile


INPUT_DIGEST = "ef1be4b3e7d2e1d8deb28770b9295bf35916b86dee90b1e2f3c8056fdecf3e13"
NAMES = "ABEC"
HISTORIES = (list("BEA"), list("EAB"))
ACTIONS = ("mix0", "mix1", "mix2", "clean0", "clean1", "clean2")
EVENTS = (None,) + tuple([s, t] for t in range(25, 46) for s in NAMES)
SINGLE = tuple(f"q{i}" for i in range(6))
MODELED = ("nominal", *SINGLE)
OUTSIDE = ("ends", "middle")
RULES = ("next_use", "budget", "counts", "total", "common", "cover", "slack", "most_work")
ROLES = {"gain": ("q0", ["A", 26]), "rescue": ("q1", ["C", 31]), "outside": ("ends", ["B", 34])}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_work(record, rejected):
    # A rejected alternative needs all earlier profiles plus the first
    # failing event. Every survivor needs the full sweep. Reuse the same
    # reference once per profile through the last alternative considered.
    survivors = len(ACTIONS) - 1 - len(rejected)
    periods = [MODELED.index(profile) + 1 for profile, _, _ in rejected.values()]
    periods.extend([len(MODELED)] * survivors)
    checks = sum(MODELED.index(p) * len(EVENTS) + e + 1 for p, e, _ in rejected.values())
    checks += survivors * len(MODELED) * len(EVENTS)
    forecasts = sum(periods) + max(periods)
    require(record["forecasts"] == forecasts and record["branch_checks"] == checks,
            "logical work differs from first violations")


def verify_choices(row, eligibility, work_totals):
    """Rebuild eligibility from every recorded branch, even after an early rejection."""
    jobs, scores, choices = row["jobs"], row["scores"], row["choices"]
    require(set(scores) == {*MODELED, *OUTSIDE, "margin"}, "wrong service profiles")
    require(set(choices) == set(RULES) and len(row["rejections"]) == len(row["work"]) == 2,
            "wrong rule or history set")
    for pair in scores.values():
        require(len(pair) == 2 and all(set(t) == set(ACTIONS) for t in pair), "incomplete actions")
        for table in pair:
            for masks in table.values():
                require(len(masks) == len(EVENTS) and all(
                    type(m) is int and 0 <= m < 1024 and m & 7 == 7 for m in masks), "invalid timely mask")
    sources = [s for s, _, _ in jobs]
    order = sorted(ACTIONS, key=lambda a: (a.startswith("clean"),
                                           -sources.index(NAMES[int(a[-1])]), int(a[-1])))
    ref = order[0]
    work = {s: sum(w for source, w, _ in jobs if source == s) for s in NAMES[:3]}
    least = min(order[:3], key=lambda a: work[NAMES[int(a[-1])]])
    expected = {key: [] for key in RULES}
    expected.update(next_use=[ref, ref], most_work=[least, least])
    allowed, joint = set(order), Counter()
    for h in range(2):
        nominal, aggregate, rejected = {}, Counter(), {}
        id_ok, count_ok = set(order), set(order)
        slack_ok = set(order)
        for profile in (*MODELED, "margin"):
            table = scores[profile][h]
            if profile == "margin":
                for a in order:
                    require(all(x | y == y for x, y in zip(table[a], scores["nominal"][h][a], strict=True)),
                            "tighter deadlines added a credit")
            for a in order:
                if profile != "margin":
                    aggregate[a] += sum(map(int.bit_count, table[a]))
                for event, (c, r) in enumerate(zip(table[a], table[ref], strict=True)):
                    if c | r != c:
                        id_ok.discard(a)
                        if profile in ("nominal", "margin"):
                            slack_ok.discard(a)
                        if profile != "margin":
                            rejected.setdefault(a, [profile, event, r & ~c])
                    if c.bit_count() < r.bit_count():
                        count_ok.discard(a)
            if profile == "nominal":
                nominal = dict(aggregate)
                expected["cover"].append(max((a for a in order if a in id_ok), key=nominal.get))
            if profile == MODELED[-1]:
                eligibility["alternatives"] += len(ACTIONS) - 1
                eligibility["id_eligible"] += len(id_ok) - 1
                eligibility["count_eligible"] += len(count_ok) - 1
                eligibility["different_eligibility"] += len(id_ok ^ count_ok)
                eligibility["different_count_choice"] += choices["counts"][h] != choices["budget"][h]
                allowed.intersection_update(id_ok)
                joint.update(aggregate)
                for rule, options in (("budget", id_ok), ("counts", count_ok), ("total", order)):
                    expected[rule].append(max((a for a in order if a in options), key=aggregate.get))
        expected["slack"].append(max((a for a in order if a in slack_ok), key=nominal.get))
        recorded = row["rejections"][h]
        require(recorded == rejected and all(type(v[1]) is type(v[2]) is int for v in recorded.values()),
                f"incorrect first violations at queue {row['index']}, history {h}")
        verify_work(row["work"][h], rejected)
        for key in ("forecasts", "branch_checks"):
            work_totals[key] += row["work"][h][key]
    expected["common"] = [max((a for a in order if a in allowed), key=joint.get)] * 2
    for rule, pair in expected.items():
        require(choices[rule] == pair, f"wrong {rule} choice at queue {row['index']}")


def count(row, totals):
    choices = row["choices"]
    for profile in totals:
        for h, table in enumerate(row["scores"][profile]):
            baseline = table[choices["next_use"][h]]
            for rule, picks in choices.items():
                cell = totals[profile].setdefault(rule, Counter())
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


def candidate(row, role):
    choices = row["choices"]
    for h in range(2):
        for profile in OUTSIDE if role == "outside" else SINGLE:
            table = row["scores"][profile][h]
            reference = table[choices["next_use"][h]]
            budget = table[choices["budget"][h]]
            cover = table[choices["cover"][h]]
            for e in range(1, len(EVENTS)):
                lost = reference[e] & ~budget[e]
                if ((role == "gain" and budget[e] & ~reference[e])
                        or (role == "rescue" and (reference[e] & ~cover[e]) and not lost)
                        or (role == "outside" and lost)):
                    return dict(index=row["index"], history=h, profile=profile, change=EVENTS[e], fallback=False)


def select(candidates):
    selected, used = {}, set()
    for role, (profile, event) in ROLES.items():
        picked = next((s for s in candidates[role] if s["index"] not in used), None)
        if picked is None:
            index = next(i for i in range(len(ROLES)) if i not in used)
            picked = dict(index=index, history=0, profile=profile, change=event, fallback=True)
        used.add(picked["index"])
        selected[role] = picked
    return selected


def check_traces(path, rows, selected):
    remaining = {(role, *cell) for role, pick in selected.items()
                 for cell in product(("nominal", pick["profile"]), range(2), ACTIONS, (False, True))}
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
            if profile in SINGLE:
                jobs[SINGLE.index(profile)][1] += 1
            elif profile == "ends":
                jobs[0][1] += 1
                jobs[-1][1] += 1
            elif profile == "middle":
                jobs[3][1] += 2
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
    totals = {profile: {} for profile in (*MODELED, *OUTSIDE)}
    eligibility, work = Counter(), Counter()
    candidates, retained = {role: [] for role in ROLES}, {}
    inputs_path = folder / "queues.jsonl"
    require(hashlib.sha256(inputs_path.read_bytes()).hexdigest() == INPUT_DIGEST, "queue file changed")
    size = 0
    with (inputs_path.open() as inputs, (folder / "decisions.jsonl").open() as decisions,
          gzip.open(folder / "rows.jsonl.gz", "rt") as saved):
        for index, (source, decision, line) in enumerate(zip(inputs, decisions, saved, strict=True)):
            queue, row = json.loads(source), json.loads(line)
            require(row["index"] == index and len(row["jobs"]) == 6
                    and all(row[k] == v for k, v in queue.items()), f"input mismatch at index {index}")
            require(json.loads(decision) == {k: row[k] for k in ("index", "choices", "rejections", "work")},
                    f"decision record mismatch at index {index}")
            verify_choices(row, eligibility, work)
            count(row, totals)
            size += 1
            # Each role excludes at most two previously chosen queues. Keep only
            # the earliest three qualifying rows per role plus three fallbacks.
            if index < len(ROLES):
                retained[index] = row
            for role, options in candidates.items():
                if len(options) < len(ROLES) and (found := candidate(row, role)):
                    options.append(found)
                    retained[index] = row
    require(size == 1024, "incomplete input set")
    selected = select(candidates)
    return dict(queues=size, totals=totals, selected=selected, eligibility=eligibility, work=work,
                diagnostics=check_traces(folder / "raw.zip", retained, selected))


if __name__ == "__main__":
    print(json.dumps(recount(Path(__file__).parent), indent=2, sort_keys=True))
