"""Recount the saved services without importing the scheduler or its simulator."""

from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path


INPUT_DIGEST = "54991ee368c21d293c1c0be54c38e8b10a5cf9d9d2125469eb5e798c6ba54e92"
TARGETS = "ABCDEF"
RULES = ("immediate", "drain", "fifo", "edf", "shortest", "head", "blind", "guard", "moore", "anchor")
HISTORIES = (
    {}, {"X": 1}, {"Y": 1}, {"X": 5}, {"Y": 5}, {"X": 1, "Y": 8}, {"Y": 1, "X": 8},
    *({aux: 1, own: 8} for aux in "XY" for own in TARGETS),
)
FALLBACK = {"gain": 1, "loss": 2, "promise": 5, "interrupted": 7}
NEVER = float("inf")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), "duplicate JSON key")
    return data


def protected(jobs, revoked):
    """Determine commitments before looking at any scheduling decisions."""
    ids = set()
    finish = 0
    for i in sorted(range(6), key=lambda j: (jobs[j][3], j)):
        aux, _, service, due = jobs[i]
        finish += service
        if finish <= due < min(revoked.get(TARGETS[i], NEVER), revoked.get(aux, NEVER)):
            ids.add(i)
    return ids


def replay(run, jobs, revoked, promises, totals):
    """Verify each dispatched action and derive outcomes from the release checks."""
    require(set(run) == {"actions", "ack"} and isinstance(run["actions"], list), "invalid run")
    pending = dict.fromkeys(range(6), (0, 0))  # attempt number and enqueue time
    expected = [None] * 6
    timely, repaired = set(), set()
    clock = wait = denied = 0
    interrupted = False
    for row in run["actions"]:
        require(isinstance(row, list) and len(row) == 5 and all(
            type(x) is int for x in row[:4]), "invalid service row")
        i, retry, start, end, reason = row
        require(i in pending and start == clock, "duplicate, missing or overlapping service")
        attempt, arrival = pending.pop(i)
        aux, passes, service, due = jobs[i]
        own_loss = revoked.get(TARGETS[i], NEVER)
        require(retry == attempt and start < own_loss, "wrong attempt or canceled at dispatch")
        require(end == start + service + retry * (3 + passes), "incorrect service duration")
        clock = end
        wait += start - arrival
        if retry:
            repaired.add(i)
            interrupted |= start < own_loss <= end
        if own_loss <= end or (not retry and revoked.get(aux, NEVER) <= end):
            require(reason == "source_revoked", "missing withdrawal refusal")
            denied += 1
            if own_loss > end:
                pending[i] = (1, end)
        else:
            require(reason == "committed", "unexpected denial")
            expected[i] = end
            if end <= due:
                timely.add(i)

    require(all(revoked.get(TARGETS[i], NEVER) <= clock for i in pending), "unserved active report")
    require(run["ack"] == expected and all(
        a is None or type(a) is int for a in run["ack"]), "incorrect acknowledgments")
    stored = sum(a is not None for a in expected)
    totals.update(cases=1, offered=6, timely=len(timely), stored=stored,
                  late=stored - len(timely), withdrawn=6 - stored,
                  retries=len(repaired), timely_retries=len(repaired & timely), denied=denied,
                  protected=len(promises), missed_protected=len(promises - timely), busy=clock, wait=wait)
    return timely, interrupted


def select(matches):
    used, selected = set(), {}
    for role, default in FALLBACK.items():
        index = next((i for i in matches[role] if i not in used), None)
        fallback = index is None
        if fallback:
            index = next(i for i in range(1024) if i not in used)
        used.add(index)
        selected[role] = dict(index=index, event=matches[role].get(index, default), fallback=fallback)
    return selected


def recount(directory):
    inputs = directory / "bursts.jsonl"
    require(hashlib.sha256(inputs.read_bytes()).hexdigest() == INPUT_DIGEST, "changed burst inputs")
    totals = {name: Counter() for name in RULES}
    matches = {role: {} for role in FALLBACK}
    with inputs.open() as bursts, gzip.open(directory / "rows.jsonl.gz", "rt", encoding="utf-8") as rows:
        for index in range(1024):
            burst = json.loads(bursts.readline())
            require(burst["index"] == index and burst["split"] == "screen", "wrong screen input")
            for event, revoked in enumerate(HISTORIES):
                promises = protected(burst["jobs"], revoked)
                row = json.loads(rows.readline(), object_pairs_hook=unique)
                require(set(row) == {"index", "event", "runs"} and set(row["runs"]) == set(RULES),
                        "wrong rules or row schema")
                require(type(row["index"]) is int and row["index"] == index and
                        type(row["event"]) is int and row["event"] == event, "incorrect row order")
                timely, interrupted = {}, {}
                for name, run in row["runs"].items():
                    timely[name], interrupted[name] = replay(run, burst["jobs"], revoked, promises, totals[name])
                anchor, drain = timely["anchor"], timely["drain"]
                for name, ids in timely.items():
                    totals[name].update(added_vs_drain=len(ids - drain), lost_vs_drain=len(drain - ids),
                                        added_vs_anchor=len(ids - anchor), lost_vs_anchor=len(anchor - ids))
                if event:
                    qualifies = dict(gain=anchor > timely["guard"], loss=anchor < timely["guard"],
                                     promise=promises - timely["moore"], interrupted=interrupted["anchor"])
                    for role, eligible in qualifies.items():
                        if eligible:
                            matches[role].setdefault(index, event)
        require(not rows.read(1), "unexpected extra rows")
    return dict(totals=totals, selected=select(matches))


if __name__ == "__main__":
    print(json.dumps(recount(Path(__file__).resolve().parent), indent=2, sort_keys=True))
