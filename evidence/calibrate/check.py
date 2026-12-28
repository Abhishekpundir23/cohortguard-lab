"""Recount the published pilot from its archive without importing the lab.

The timing fit at the end is exploratory. Both estimates know the completed
action order. This is separate from the protocol's shared-unit decision.
"""

from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
DIGEST = "4510ba1255ca5db5ff361d6c38d938cd9362997f2f58cdd455b6a132e1af31ac"
HISTORIES = {0: 1, 8: 0, 6: 3, 7: 6, 17: 14}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sample(values):
    seq = sorted(values)
    return dict(count=len(seq), min=seq[0], median=median(seq),
                p90=seq[len(seq) - len(seq) // 10 - 1], max=seq[-1])


def read_cases():
    data = (ROOT / "cases.jsonl").read_bytes()
    require(sha256(data).hexdigest() == DIGEST, "wrong case registry")
    specs = [json.loads(line) for line in data.splitlines()]
    previous = {}
    with gzip.open(ROOT.parent / "margin" / "rows.jsonl.gz", "rt") as rows:
        for line in rows:
            row = json.loads(line)
            i = row["index"]
            if i > max(HISTORIES):
                break
            if row["profile"] == "plan" and HISTORIES.get(i) == row["event"]:
                require(i not in previous, "repeated row")
                previous[i] = row["runs"]
    with ZipFile(ROOT / "raw.zip") as z:
        require(len(z.namelist()) == len(set(z.namelist())) == 320, "unexpected archive entries")

        def read(name):
            return json.loads(z.read("run-001/" + name + ".json"))

        require(read("manifest") == dict(cases=specs, state_kib=4096), "wrong run")
        require(read("failures") == [], "run not complete")
        require(z.read("fixture.log").decode().splitlines() == [s["case"] for s in specs],
                "execution order changed")
        for pos, spec in enumerate(specs):
            actions = read(spec["case"] + "/trace")["actions"]
            order = "".join("ABCDEFabcdef"[i + 6 * retry] for i, retry, *_ in actions)
            require(order == previous[spec["index"]][spec["rule"]], "different dispatch")
            require(spec["warmup"] == (pos < 5), "wrong warmup")
            if pos >= 5:
                yield spec, actions, read(spec["case"] + "/timing")


def components(spec, actions, data):
    spans = {(name, key): (a, b) for name, key, a, b in data["spans"]}
    require(len(spans) == len(data["spans"]), "duplicate operation")

    def duration(name, key):
        start, stop = spans[name, key]
        return stop - start

    yield "init", duration("init", spec["rule"])
    for source, _ in spec["changes"]:
        yield "publish", duration("publish", source)
    for i, retry, _, _, result in actions:
        key = f"q{i}-{retry}"
        yield "choose", duration("choose", key)
        if retry:
            start, end = spans["regenerate", key]
            nested = sum(b - a for (op, _), (a, b) in spans.items()
                         if op == "publish" and a >= start and b <= end)
            yield spec["jobs"][i][1], end - start - nested
        if result == "committed":
            yield "commit", duration("store", key)
        else:
            yield "refusal", duration("store", key)
            yield "record", duration("record", key)


def exploratory(rows):
    """Exclude a whole burst and every rule/repeat on it from each fit."""
    results = {}
    errors = {"components": [], "scalar": []}
    for excluded in sorted({r["family"] for r in rows}):
        train = [r for r in rows if r["family"] != excluded]
        unit = median(t / cost for r in train for cost, t in r["original"])
        times = defaultdict(list)
        for r in train:
            for op, t in r["parts"]:
                times[op].append(t)
        medians = {op: median(v) for op, v in times.items()}
        passes = [n for n in medians if isinstance(n, int)]
        lo, hi = min(passes), max(passes)
        require(lo < hi, "need two scan lengths")
        slope = (medians[hi] - medians[lo]) / (hi - lo)
        for n in (1, 2, 3):
            medians[n] = medians[lo] + slope * (n - lo)
        group = {k: [] for k in errors}
        for r in rows:
            if r["family"] != excluded:
                continue
            predictions = dict(scalar=unit * r["ticks"],
                               components=sum(medians[op] for op, _ in r["parts"]))
            for method, predicted in predictions.items():
                error = abs(predicted - r["elapsed"]) / r["elapsed"]
                group[method].append(error)
                errors[method].append(error)
        results[excluded] = {k: sample(v) for k, v in group.items()}
    return dict(by_excluded_burst=results, pooled={k: sample(v) for k, v in errors.items()})


def recount():
    summary = json.loads((ROOT / "summary.json").read_text())
    original, regen, times = defaultdict(list), defaultdict(list), defaultdict(dict)
    counts, attempts = Counter(), Counter()
    decisions, rows = [], []
    for spec, actions, data in read_cases():
        rule, family, rep = spec["rule"], spec["family"], spec["repeat"]
        require(rep not in times[family, rule], "repeated timing")
        times[family, rule][rep] = data["elapsed_ns"]
        parts = list(components(spec, actions, data))
        require(sum(t for op, t in parts) <= data["elapsed_ns"], "overcount")
        for op, t in parts:
            if isinstance(op, int):
                regen[op].append(t)
            elif op == "choose":
                decisions.append(t)
            counts["regenerate" if isinstance(op, int) else op] += 1
        originals = []
        for i, retry, _, _, result in actions:
            cost = spec["jobs"][i][2]
            if not retry:
                attempts[cost, result] += 1
                if result == "committed":
                    store, = [b - a for op, k, a, b in data["spans"]
                              if op == "store" and k == f"q{i}-0"]
                    original[cost].append(store)
                    originals.append((cost, store))
        rows.append(dict(family=family, elapsed=data["elapsed_ns"], parts=parts,
                         original=originals, ticks=actions[-1][3] / 4))
    require(len(rows) == 100 and len(times) == 20, "wrong sample size")
    deviations = []
    deltas = defaultdict(list)
    for (family, rule), repeats in times.items():
        require(set(repeats) == set(range(5)), "missing repeat")
        mid = median(repeats.values())
        for rep, t in repeats.items():
            deviations.append(abs(mid - t) / mid)
            if rule != "margin":
                deltas[rule].append(times[family, "margin"][rep] - t)
    for rule, v in deltas.items():
        require(summary["margin_minus_control"][rule] == dict(
            faster=sum(d < 0 for d in v), slower=sum(d > 0 for d in v), tie=v.count(0),
            delta_ns=sample(v)), "incorrect pairing")
    require(sample(deviations) == summary["repeat_noise"]["absolute_relative_deviation"],
            "incorrect noise")
    for op, n in counts.items():
        require(summary["operations_ns"][op]["count"] == n, "incorrect operation count")
    for name, groups, levels in (("original_commit_ns_by_cost", original, range(1, 5)),
                                 ("regenerate_ns_by_passes", regen, range(1, 4))):
        require([k for k in levels if k not in groups] == summary[name]["missing"], "coverage")
        for k, v in groups.items():
            require(summary[name]["groups"][str(k)] == sample(v), "incorrect component")
    unit = median(t / k for k, values in original.items() for t in values)
    estimates = dict(original_commit=unit, choose=4 * median(decisions),
                     regenerate=median(t / (k + 3) for k, values in regen.items() for t in values))
    require(estimates == summary["tick"]["estimates_ns"], "incorrect unit")
    require(estimates["choose"] < unit / 2 and estimates["regenerate"] > unit * 2
            and summary["tick"]["eligible_for_further_testing"] is False, "shared unit result")
    return dict(matched_prior_orders=len(rows) + 5, measured=len(rows), operations=dict(counts),
                original_by_cost={k: {s: attempts[k, s] for s in ("committed", "source_revoked")}
                                  for k in range(1, 5)},
                tick_estimates_ns=estimates, p90_relative_deviation=sample(deviations)["p90"],
                pairs_checked=sum(map(len, deltas.values())),
                exploratory_absolute_relative_error=exploratory(rows))


if __name__ == "__main__":
    print(json.dumps(recount(), indent=2, sort_keys=True))
