"""Descriptive statistics for complete, independently replayed development panels."""

from collections import Counter, defaultdict
from statistics import median

from cohortguard.deadline import check
from .calibrate_stats import distribution
from .live_inputs import INDICES, RULES, registry


def _totals(rows):
    counts = Counter()
    for r in rows:
        strict = set(r["strict"])
        counts.update(cases=1, offered=6, changes=len(r["changes"]),
                      overlap_cases=int(r["overlaps"] > 0),
                      missed_protected=len(set(r["protected"]) - strict),
                      strict_recoveries=len(strict.intersection(r["recovered"])))
        for key in ("promised", "protected", "stored", "strict", "timely",
                    "retried", "recovered", "canceled"):
            counts[key] += len(r[key])
        for key in ("denied", "read_denied", "choices", "switches", "label2", "overlaps", "crossed"):
            counts[key] += r[key]
    return dict(counts, elapsed_ns=distribution(r["elapsed_ns"] for r in rows),
                return_lag_ns=distribution(t for r in rows for t in r["return_lag_ns"]),
                publish_lag_ns=distribution(t for r in rows for t in r["publish_lag_ns"]))


def _compare(blocks, control):
    """Differences are reserve minus control. Rescues use the fixed promises only."""
    rescued, displaced, elapsed = [], [], []
    changed = gained = lost = 0
    for (index, repeat), block in sorted(blocks.items()):
        a, b = block["reserve"], block[control]
        changed += a["order"] != b["order"]
        elapsed.append(a["elapsed_ns"] - b["elapsed_ns"])
        positive = set(a["strict"]).difference(b["strict"])
        negative = set(b["strict"]).difference(a["strict"])
        gained += len(positive)
        lost += len(negative)
        rescued.extend([index, repeat, i] for i in a["protected"] if i in positive)
        displaced.extend([index, repeat, i] for i in a["protected"] if i in negative)
    return dict(pairs=len(blocks), changed_orders=changed,
                rescued=len(rescued), displaced=len(displaced),
                rescued_ids=rescued, displaced_ids=displaced,
                missed_protected_delta=len(displaced) - len(rescued),
                gained_strict=gained, lost_strict=lost, strict_delta=gained - lost,
                elapsed_delta_ns=distribution(elapsed))


def _panel(blocks):
    return dict(policies={r: _totals([b[r] for b in blocks.values()]) for r in RULES},
                reserve_minus_control={r: _compare(blocks, r) for r in RULES if r != "reserve"})


def summarize(rows):
    """Require every registered observation once. Keep warmups out of all contrasts."""
    pending = {spec["case"]: spec for spec in registry()}
    blocks, samples = defaultdict(dict), defaultdict(list)
    warmup, measured = [], []
    for r in rows:
        spec = pending.pop(r["case"], None)
        check(spec and all(r[k] == spec[k] for k in ("rule", "index", "repeat", "warmup", "changes")),
              "incorrect or duplicate observation")
        check(type(r["elapsed_ns"]) is int and r["elapsed_ns"] > 0, "invalid elapsed time")
        check(len(r["return_lag_ns"]) == len(r["publish_lag_ns"]) == len(r["changes"]),
              "missing change measurements")
        if r["warmup"]:
            warmup.append(r)
            continue
        measured.append(r)
        blocks[r["index"], r["repeat"]][r["rule"]] = r
        samples[r["index"], r["rule"]].append(r["elapsed_ns"])
    check(not pending, "incomplete development panel")

    deviations = {"unchanged": [], "changed": []}
    bursts = {}
    for index in INDICES:
        group = {key: b for key, b in blocks.items() if key[0] == index}
        reference = group[index, 0]["reserve"]
        promised, protected = reference["promised"], reference["protected"]
        check(all((r["promised"], r["protected"]) == (promised, protected)
                  for block in group.values() for r in block.values()), "changed promise list")
        bucket = deviations["changed" if reference["changes"] else "unchanged"]
        panel = _panel(group)
        for rule in RULES:
            times = samples[index, rule]
            middle = median(times)
            panel["policies"][rule]["relative_spread"] = (max(times) - min(times)) / middle
            bucket.extend(abs(t - middle) / middle for t in times)
        bursts[str(index)] = dict(panel, promised=promised, protected=protected,
                                  excluded=sorted(set(promised) - set(protected)))

    noise = {k: distribution(v) for k, v in deviations.items()}
    totals = _totals(measured)
    checks = dict(noise_within_limit=noise["unchanged"]["p90"] <= 0.06,
                  successful_label2_original=totals["label2"] > 0,
                  service_overlap=totals["overlaps"] > 0)
    panel = _panel(blocks)
    primary = panel["reserve_minus_control"]["priced"]
    return dict(panel, status="complete" if all(checks.values()) else "inconclusive",
                checks=checks, warmup=_totals(warmup), measured=totals,
                fewer_misses_without_credit_loss=(primary["missed_protected_delta"] < 0 and
                                                  primary["strict_delta"] >= 0),
                by_burst=bursts, noise=noise)
