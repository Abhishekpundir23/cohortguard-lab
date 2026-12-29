"""Paired observations for the registered writer admission experiment."""

from collections import defaultdict
from statistics import median

from cohortguard.deadline import check
from .calibrate_stats import distribution
from .live_stats import _totals
from .writer_inputs import INDICES, MODES, REPEATS, registry


SERVICE = ("entry", "queue", "setup", "acquire", "execute", "commit", "close", "exit")
GRANT = ("dispatch", *SERVICE, "notify")


def _validate(row):
    n = len(row["changes"])
    check(len(row["grant"]) == len(row["publish_lag_ns"]) == len(row["return_lag_ns"]) == n,
          "missing grant timings")
    check(row["service"] and type(row["elapsed_ns"]) is int and row["elapsed_ns"] > 0,
          "missing service timings")
    check(all(type(row[k]) is int and 0 <= row[k] <= n for k in ("unseen", "after_last")),
          "invalid visibility count")
    for lane, stages in (("grant", GRANT), ("service", SERVICE)):
        for txn in row[lane]:
            check(all(type(txn[k]) is int and txn[k] >= 0 for k in (*stages, "total"))
                  and sum(txn[k] for k in stages) == txn["total"], "invalid stage durations")
    for txn, lag in zip(row["grant"], row["publish_lag_ns"], strict=True):
        check(type(txn["passed"]) is int and 0 <= txn["passed"] <= len(row["service"])
              and (row["mode"] == "native" or not txn["passed"]), "invalid overtake count")
        check(txn["total"] == lag, "publication lag mismatch")


def _mode(rows):
    grants = [g for r in rows for g in r["grant"]]
    service = [t for r in rows for t in r["service"]]
    return dict(_totals(rows),
                unseen=sum(r["unseen"] for r in rows),
                after_last=sum(r["after_last"] for r in rows),
                no_visible_change_cases=sum(r["unseen"] == len(r["changes"]) > 0 for r in rows),
                passed=sum(g["passed"] for g in grants),
                grants_passed=sum(g["passed"] > 0 for g in grants),
                grant_ns={k: distribution(g[k] for g in grants) for k in (*GRANT, "total")},
                service_ns={k: distribution(t[k] for t in service) for k in (*SERVICE, "total")})


def _paired(blocks):
    """Always subtract native from FIFO. Match each change within its own burst and repeat."""
    rescued, displaced, elapsed = [], [], []
    gained = lost = different = stored = retries = 0
    lags = defaultdict(list)
    for (index, repeat), pair in sorted(blocks.items()):
        f, n = pair["fifo"], pair["native"]
        check(f["changes"] == n["changes"], "different requested changes")
        elapsed.append(f["elapsed_ns"] - n["elapsed_ns"])
        different += f["order"] != n["order"]
        stored += len(f["stored"]) - len(n["stored"])
        retries += len(f["retried"]) - len(n["retried"])
        positive = set(f["strict"]) - set(n["strict"])
        negative = set(n["strict"]) - set(f["strict"])
        gained += len(positive)
        lost += len(negative)
        rescued.extend([index, repeat, i] for i in f["protected"] if i in positive)
        displaced.extend([index, repeat, i] for i in f["protected"] if i in negative)
        for ordinal, (a, b) in enumerate(zip(f["publish_lag_ns"], n["publish_lag_ns"], strict=True), 1):
            lags[str(ordinal)].append(a - b)
    flat = [d for group in lags.values() for d in group]
    return dict(pairs=len(blocks), changed_orders=different,
                rescued=len(rescued), displaced=len(displaced),
                rescued_ids=rescued, displaced_ids=displaced,
                missed_protected_delta=len(displaced) - len(rescued),
                gained_strict=gained, lost_strict=lost, strict_delta=gained - lost,
                stored_delta=stored, retried_delta=retries, elapsed_delta_ns=distribution(elapsed),
                earlier=sum(d < 0 for d in flat), tied=flat.count(0), later=sum(d > 0 for d in flat),
                publish_lag_delta_ns=distribution(flat),
                publish_lag_delta_by_ordinal_ns={k: distribution(v) for k, v in lags.items()})


def _panel(blocks):
    return dict(modes={m: _mode([b[m] for b in blocks.values()]) for m in MODES},
                fifo_minus_native=_paired(blocks))


def summarize(rows):
    """Require a complete verified panel. Keep all cases even if the noise check fails."""
    pending = {s["case"]: s for s in registry()}
    blocks = defaultdict(dict)
    warm, measured = [], []
    for row in rows:
        spec = pending.pop(row["case"], None)
        check(spec and all(row[k] == spec[k] for k in
                           ("index", "repeat", "mode", "rule", "changes", "warmup")),
              "wrong or duplicate case")
        _validate(row)
        if row["warmup"]:
            warm.append(row)
            continue
        blocks[row["index"], row["repeat"]][row["mode"]] = row
        measured.append(row)
    check(not pending and len(warm) == len(MODES) and len(blocks) == REPEATS * len(INDICES) and
          all(set(pair) == set(MODES) for pair in blocks.values()), "incomplete writer panel")

    deviations = {m: {"unchanged": [], "changed": []} for m in (*MODES, "pooled")}
    bursts = {}
    for index in sorted({i for i, _ in blocks}):
        group = {k: v for k, v in blocks.items() if k[0] == index}
        ref = next(iter(group.values()))["native"]
        promised, protected = ref["promised"], ref["protected"]
        check(len(group) == REPEATS and
              all((r["promised"], r["protected"]) == (promised, protected)
                  for b in group.values() for r in b.values()), "changed promises")
        bucket = "changed" if ref["changes"] else "unchanged"
        panel = _panel(group)
        for m in MODES:
            times = [b[m]["elapsed_ns"] for b in group.values()]
            mid = median(times)
            panel["modes"][m]["relative_spread"] = (max(times) - min(times)) / mid
            # With six repeats, normalize to the midpoint of the two middle measurements.
            for t in times:
                error = abs(t - mid) / mid
                deviations[m][bucket].append(error)
                deviations["pooled"][bucket].append(error)
        bursts[str(index)] = dict(panel, promised=promised, protected=protected,
                                  excluded=sorted(set(promised) - set(protected)))
    noise = {m: {k: distribution(v) for k, v in buckets.items()} for m, buckets in deviations.items()}
    panel = _panel(blocks)
    checks = dict(noise_within_limit=all(b["unchanged"]["p90"] <= 0.06 for b in noise.values()),
                  service_overlap=all(mode["overlaps"] > 0 for mode in panel["modes"].values()))
    return dict(panel, status="complete" if all(checks.values()) else "inconclusive",
                checks=checks, measured=_mode(measured), warmup=_mode(warm),
                noise=noise, by_burst=bursts)
