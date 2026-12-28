"""Score the predeclared burst screen against an independent simulator."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from .drain_inputs import EVENTS, RULES, TARGETS, compact, inputs
from .drain_oracle import simulate
from .drain_policy import Model, commitments, serve

FALLBACK = dict(gain=1, loss=2, promise=5, interrupted=7)


def protected(jobs, changes):
    """Fixed evaluation denominator. This function is never used by pick()."""
    mask = commitments(jobs)
    for i, job in enumerate(jobs):
        if any(t <= job[3] and source in (job[0], TARGETS[i]) for source, t in changes):
            mask &= ~(1 << i)
    return mask


def timely(jobs, run):
    return sum(1 << i for i, t in enumerate(run["ack"]) if t is not None and t <= jobs[i][3])


def metrics(run, ids, required, sets):
    retries = denied = repaired = waiting = 0
    enqueued = [0] * len(TARGETS)
    for i, retry, start, end, outcome in run["actions"]:
        waiting += start - enqueued[i]
        enqueued[i] = end
        denied += outcome != "committed"
        retries += retry
        repaired += bool(retry and ids & (1 << i))
    stored = sum(t is not None for t in run["ack"])
    result = dict(cases=1, offered=len(TARGETS), stored=stored, timely=ids.bit_count(),
                  late=stored - ids.bit_count(), withdrawn=len(TARGETS) - stored,
                  retries=retries, timely_retries=repaired, denied=denied, wait=waiting,
                  busy=run["actions"][-1][3], protected=required.bit_count(),
                  missed_protected=(required & ~ids).bit_count())
    for name in ("drain", "guard", "moore", "anchor"):
        other = sets[name]
        plus, minus = (ids & ~other).bit_count(), (other & ~ids).bit_count()
        result.update({"added_vs_" + name: plus, "lost_vs_" + name: minus,
                       "strict_gain_vs_" + name: int(plus > 0 == minus),
                       "strict_loss_vs_" + name: int(minus > 0 == plus),
                       "exchange_vs_" + name: int(plus == minus > 0),
                       "different_vs_" + name: int(ids != other)})
    return result


def conditions(sets, required, actions, changes):
    a, g = sets["anchor"], sets["guard"]
    return dict(gain=bool(a & ~g and not g & ~a), loss=bool(g & ~a and not a & ~g),
                promise=bool(required & ~sets["moore"]),
                interrupted=any(retry and source == TARGETS[i] and start < t <= end
                                for i, retry, start, end, _ in actions for source, t in changes))


def selection(matches):
    used = set()
    chosen = {}
    for family, event in FALLBACK.items():
        first = next((pair for pair in matches[family] if pair[0] not in used), None)
        i, e = first or (next(j for j in range(len(FALLBACK)) if j not in used), event)
        chosen[family] = dict(index=i, event=e, fallback=first is None)
        used.add(i)
    return chosen


def screen(stream):
    matches = {name: [] for name in FALLBACK}
    groups = {g: {name: Counter() for name in RULES}
              for g in ("all", "unchanged", "single", "double", "target")}
    for burst in inputs():
        if burst["split"] != "screen":
            break
        idx, jobs = burst["index"], burst["jobs"]
        for event, changes in enumerate(EVENTS):
            group = ("unchanged" if not event else "single" if len(changes) == 1
                     else "target" if changes[-1][0] in TARGETS else "double")
            required = protected(jobs, changes)
            runs = {}
            for name in RULES:
                run = serve(jobs, name, Model(jobs, changes))
                if run != simulate(jobs, changes, name):
                    raise ValueError(f"schedule disagreement at {idx}, {event}, {name}")
                runs[name] = run
            stream.write(compact(dict(index=idx, event=event, runs=runs)))
            sets = {rule: timely(jobs, run) for rule, run in runs.items()}
            if required & ~sets["anchor"]:
                raise ValueError(f"lost commitment at {idx}, {event}")
            for name, run in runs.items():
                row = metrics(run, sets[name], required, sets)
                groups[group][name].update(row)
                groups["all"][name].update(row)
            if event:
                for family, hit in conditions(sets, required, runs["anchor"]["actions"], changes).items():
                    if hit:
                        matches[family].append((idx, event))
    return dict(totals=groups.pop("all"), groups=groups, selected=selection(matches))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    directory = parser.parse_args().directory
    directory.mkdir(parents=True, exist_ok=False)
    with gzip.open(directory / "rows.jsonl.gz", "xt", encoding="utf-8", compresslevel=6) as stream:
        result = screen(stream)
    (directory / "summary.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(result["selected"])


if __name__ == "__main__":
    main()
