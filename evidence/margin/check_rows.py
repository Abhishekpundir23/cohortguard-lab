"""Recount each permission history and compute an independent offline limit."""

from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path


DIGEST = "54991ee368c21d293c1c0be54c38e8b10a5cf9d9d2125469eb5e798c6ba54e92"
TARGETS = "ABCDEF"
HISTORIES = (
    {}, {"X": 4}, {"Y": 4}, {"X": 20}, {"Y": 20}, {"X": 4, "Y": 32}, {"Y": 4, "X": 32},
    *({aux: 4, own: 32} for aux in "XY" for own in TARGETS),
)
PROFILES = ("exact", "plan", *(f"{kind}{i}" for kind in "sr" for i in range(6)))
RULES = ("drain", "guard", "moore", "anchor", "first", "priced", "flat", "margin")
NEVER = float("inf")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate fields")
    return result


def promises(jobs, revoked):
    """Original promise set in deadline order, fixed before any stress."""
    end, ids = 0, []
    for i in sorted(range(6), key=lambda j: (jobs[j][3], j)):
        aux, _, cost, due = jobs[i]
        end += 4 * cost
        if end <= 4 * due < min(revoked.get(aux, NEVER), revoked.get(TARGETS[i], NEVER)):
            ids.append(i)
    return ids


def limit(jobs, ids, profile):
    """Earliest completion at each feasible cardinality by deadline prefix.

    All protected originals can be attempted immediately and retain authority
    through their deadlines. A chosen subset can always go first in deadline
    order. Nonmembers can still run afterwards, regardless of lateness.
    """
    best = [0]
    for i in ids:
        cost = 4 * (jobs[i][2] + (profile == f"s{i}")) + (profile != "exact")
        for n in range(len(best), 0, -1):
            finish = best[n - 1] + cost
            if finish <= 4 * jobs[i][3]:
                if n == len(best):
                    best.append(finish)
                else:
                    best[n] = min(best[n], finish)
    return len(best) - 1


def replay(encoded, jobs, revoked, profile, promised, floor, totals):
    """Decode the chosen order without calling any scheduler or simulator."""
    require(isinstance(encoded, str) and encoded.isascii(), "invalid service order")
    pending = set(TARGETS)
    clock = kept = retries = denied = overruns = 0
    timely = set()
    fee = int(profile != "exact")
    for action in encoded:
        require(action in pending, "duplicate attempt or unavailable action")
        pending.remove(action)
        target = action.upper()
        i = TARGETS.index(target)
        own = revoked.get(target, NEVER)
        retry = action != target
        clock += fee
        require(clock < own, "dispatched a canceled report")
        aux, passes, service, due = jobs[i]
        delayed = profile == (f"r{i}" if retry else f"s{i}")
        clock += 4 * (service + delayed + (3 + passes if retry else 0))
        retries += retry
        overruns += delayed
        if own <= clock:
            denied += 1
        elif not retry and revoked.get(aux, NEVER) <= clock:
            denied += 1
            pending.add(action.lower())
        else:
            kept += 1
            if clock <= 4 * due:
                timely.add(i)
    require(all(revoked.get(t.upper(), NEVER) <= clock + fee for t in pending),
            "unfinished authorized work")
    missed = len(promised - timely)
    require(missed >= floor, "result violates minimum miss count")
    totals.update(cases=1, offered=6, protected=len(promised), floor=floor,
                  missed=missed, excess=missed - floor, timely=len(timely), stored=kept,
                  retries=retries, denied=denied, planning=fee * len(encoded), overruns=overruns)
    return timely, missed, overruns


def select(matches):
    selected, used = {}, set()
    for name, witnesses in matches.items():
        index = next((i for i in witnesses if i not in used), None)
        if index is None:
            index = next(i for i in range(1024) if i not in used)
            event, profile = 1, "r0" if name == "retry" else "s0"
        else:
            event, profile = witnesses[index]
        selected[name] = dict(index=index, event=event, profile=profile, fallback=index not in witnesses)
        used.add(index)
    return selected


def recount(directory):
    source = directory.parent / "drain" / "bursts.jsonl"
    require(hashlib.sha256(source.read_bytes()).hexdigest() == DIGEST, "changed burst inputs")
    totals = {name: Counter() for name in RULES}
    matches = {name: {} for name in ("save", "loss", "forced", "retry")}
    with source.open() as bursts, gzip.open(directory / "rows.jsonl.gz", "rt", encoding="utf-8") as rows:
        for index in range(1024):
            burst = json.loads(bursts.readline())
            require(burst["index"] == index and burst["split"] == "screen", "wrong input split")
            jobs = burst["jobs"]
            for event, revoked in enumerate(HISTORIES):
                ids = promises(jobs, revoked)
                promised = set(ids)
                mask = sum(1 << i for i in ids)
                for profile in PROFILES:
                    row = json.loads(rows.readline(), object_pairs_hook=unique)
                    require(set(row) == {"index", "event", "profile", "protected", "floor", "impossible", "runs"}
                            and isinstance(row["runs"], dict) and row["runs"].keys() == totals.keys(),
                            "invalid row schema")
                    require(all(type(row[k]) is int for k in ("index", "event", "protected", "floor", "impossible"))
                            and (row["index"], row["event"], row["profile"]) == (index, event, profile),
                            "wrong order or type")
                    floor = len(ids) - limit(jobs, ids, profile)
                    impossible = sum(1 << i for i in ids if not limit(jobs, [i], profile))
                    require((row["protected"], row["floor"], row["impossible"]) == (mask, floor, impossible),
                            "incorrect promise set or hindsight bound")
                    results = {name: replay(order, jobs, revoked, profile, promised, floor, totals[name])
                               for name, order in row["runs"].items()}
                    original, baseline, _ = results["anchor"]
                    for name, (timely, _, _) in results.items():
                        totals[name].update(impossible=impossible.bit_count(),
                                            added=len(timely - original), lost=len(original - timely))
                    if event and profile not in ("exact", "plan"):
                        final, misses, delayed = results["margin"]
                        hits = dict(save=misses < baseline, loss=misses > baseline,
                                    forced=floor > 0 and misses == floor,
                                    retry=profile.startswith("r") and delayed and final != results["priced"][0])
                        for role, hit in hits.items():
                            if hit:
                                matches[role].setdefault(index, (event, profile))
        require(not rows.read(1), "unexpected extra rows")
    return dict(totals=totals, selected=select(matches))


if __name__ == "__main__":
    print(json.dumps(recount(Path(__file__).resolve().parent), indent=2, sort_keys=True))
