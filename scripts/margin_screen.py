"""Cross the frozen service-deviation profiles with the original store bursts."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path

from .drain_inputs import TARGETS, compact
from .margin_inputs import FAMILIES, PROFILES, RULES, charge, grid, histories
from .margin_oracle import floor, simulate
from .margin_policy import Dispatcher, Model, serve


def encode(actions):
    return "".join(TARGETS[i].lower() if retry else TARGETS[i] for i, retry, *_ in actions)


def evaluate(jobs, dispatcher, event, profile):
    broker = Model(jobs, event, profile)
    runs, masks, counts = {}, {}, {}
    protected, minimum, impossible = floor(jobs, event, profile)
    for rule in RULES:
        run, fallback = serve(dispatcher, rule, broker)
        if run != simulate(jobs, event, profile, rule):
            raise ValueError(f"schedule disagreement {jobs} {event} {profile} {rule}")
        actions = run["actions"]
        order = encode(actions)
        runs[rule] = order
        mask = sum(1 << i for i, t in enumerate(run["ack"]) if t is not None and t <= dispatcher.due[i])
        masks[rule] = mask
        missed = (protected & ~mask).bit_count()
        if missed < minimum or impossible & mask:
            raise ValueError("inconsistent offline reference")
        stored = sum(t is not None for t in run["ack"])
        delayed = any(end - start != dispatcher.costs[i][retry] for i, retry, start, end, _ in actions)
        counts[rule] = dict(cases=1, offered=6, protected=protected.bit_count(), floor=minimum,
                            impossible=impossible.bit_count(), missed=missed, excess=missed - minimum,
                            timely=mask.bit_count(), stored=stored, retries=len(order) - sum(c.isupper() for c in order),
                            denied=len(order) - stored, planning=dispatcher.fee * len(order),
                            overruns=int(delayed), fallback_dispatches=fallback,
                            excess_cases=int(missed > minimum), busy=actions[-1][3])
    for name, mask in masks.items():
        plus, minus = mask & ~masks["anchor"], masks["anchor"] & ~mask
        counts[name].update(added=plus.bit_count(), lost=minus.bit_count(),
                            recovered=(plus & protected).bit_count(), displaced=(minus & protected).bit_count(),
                            better=int(counts[name]["missed"] < counts["anchor"]["missed"]),
                            worse=int(counts[name]["missed"] > counts["anchor"]["missed"]))
    final = counts["margin"]
    hits = dict(save=final["better"], loss=final["worse"],
                forced=minimum > 0 and final["missed"] == minimum,
                retry=profile.startswith("r") and final["overruns"] and masks["margin"] != masks["priced"])
    return dict(protected=protected, floor=minimum, impossible=impossible, runs=runs), counts, hits


def empty():
    return {rule: Counter() for rule in RULES}


def burst(item):
    i, jobs = item
    matches, lines = {}, []
    profiles = {p: empty() for p in PROFILES}
    pickers = [Dispatcher(jobs, p) for p in (0, 1)]
    for e, changes in histories():
        for p in PROFILES:
            row, counts, hits = evaluate(jobs, pickers[charge(p)], changes, p)
            lines.append(compact(dict(index=i, event=e, profile=p, **row)))
            for name, values in counts.items():
                profiles[p][name].update(values)
            if e and p not in ("exact", "plan"):
                for name, hit in hits.items():
                    if hit:
                        matches.setdefault(name, (e, p))
    return "".join(lines), profiles, matches


def select(matches):
    selected, used = {}, set()
    for name in FAMILIES:
        first = next((i for i in matches[name] if i not in used), None)
        i = first if first is not None else next(j for j in range(4) if j not in used)
        event, profile = matches[name].get(i, (1, "r0" if name == "retry" else "s0"))
        selected[name] = dict(index=i, event=event, profile=profile, fallback=first is None)
        used.add(i)
    return selected


def screen(items, stream):
    matches = {name: {} for name in FAMILIES}
    profiles = {p: empty() for p in PROFILES}
    for i, (lines, scores, found) in enumerate(items):
        stream.write(lines)
        for p, rules in scores.items():
            for name, values in rules.items():
                profiles[p][name].update(values)
        for name, hit in found.items():
            matches[name][i] = hit
        if (i + 1) % 128 == 0:
            print(i + 1, "bursts complete", flush=True)
    totals = empty()
    for scores in profiles.values():
        for name, values in scores.items():
            totals[name].update(values)
    return dict(profiles=profiles, totals=totals, selected=select(matches))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--workers", type=int, default=1, choices=(1, 2, 3))
    args = parser.parse_args()
    directory = args.directory
    directory.mkdir(parents=True, exist_ok=False)
    with gzip.open(directory / "rows.jsonl.gz", "xt", encoding="utf-8", compresslevel=6) as stream:
        if args.workers == 1:
            result = screen(map(burst, enumerate(grid())), stream)
        else:
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                result = screen(pool.map(burst, enumerate(grid())), stream)
    (directory / "summary.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(result["selected"])


if __name__ == "__main__":
    main()
