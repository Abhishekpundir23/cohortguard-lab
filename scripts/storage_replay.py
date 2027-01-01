"""Audit each export, reconstruct authority and compare paired calls and clocks."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from fractions import Fraction
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import sqlite3
from statistics import median

from cohortguard.deadline import check
from cohortguard.resources import summarize
from .drain_inputs import compact
from .drain_replay import _load
from .eviction_replay import _same
from .handoff_trace import verify_case
from .readset_replay import logical
from .storage_inputs import HISTORIES, REPEATS, STORES, registry

DIGEST = "63ac0f191394f643aa43c9fd8b78fd171ac274a27e3d25e90199e7596f953aae"
COSTS = ("wall_ns", "commit_ns", "execute_ns", "other_ns")


def verify_export(path, item):
    data = path.read_bytes()
    check(not path.is_symlink() and _same(item, dict(size=len(data), sha256=sha256(data).hexdigest())),
          "export size or digest mismatch")


def mode_checks(trace):
    txs, probes = trace["transactions"], trace["modes"]
    check(len(probes) == 1 + len(txs), "expected a schema probe and one per ticket")
    page_size = probes[0]["page_size"]
    check(type(page_size) is int and 512 <= page_size <= 65536 and page_size & (page_size - 1) == 0,
          "invalid page size")
    config = dict(journal_mode="delete", synchronous=2, page_size=page_size, foreign_keys=1)
    elapsed = 0
    for i, probe in enumerate(probes):
        start, end = probe["begin"], probe["end"]
        check(_same(probe, dict(config, begin=start, end=end)), "inconsistent SQLite mode")
        left, right = (trace["setup"], txs[0]["arrival"]) if i == 0 else (
            txs[i - 1]["acquired"], txs[i - 1]["executed"])
        check(type(start) is int and type(end) is int and left <= start <= end <= right,
              "probe outside transaction")
        if i > 11:
            elapsed += end - start
    return config, elapsed


def verified_row(path, spec, device, small=False):
    row = verify_case(path, spec, small)
    trace = _load(path / "trace.json")
    check(_same(trace["device"], device), "wrong ledger device")
    config, probe = mode_checks(trace)
    service = trace["transactions"][11:]
    executed = sum(t["executed"] - t["acquired"] for t in service)
    committed = sum(t["committed"] - t["executed"] for t in service)
    other = row["wall_ns"] - executed - committed
    check(other >= 0 and executed >= probe and row["wait_match"], "invalid service accounting")
    row.update(storage=spec["storage"], execute_ns=executed, commit_ns=committed, other_ns=other,
               probe_ns=probe, setup=trace["setup"], end=trace["end"])
    with closing(sqlite3.connect((path / "ledger.sqlite").resolve().as_uri() + "?mode=ro",
                                 uri=True)) as db:
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "damaged ledger")
        check(db.execute("PRAGMA page_size").fetchone()[0] == config["page_size"], "wrong page size")
        captures = db.execute("SELECT artifact_id, payload FROM escrow_artifacts "
                              "ORDER BY artifact_id").fetchall()
    # Compare all actual decisions, including unsuccessful attempts and notices.
    decisions = ([e[:-2] for e in trace["events"]], [e[:-2] for e in trace["publisher"]],
                 [c[2] for c in trace["checks"]], logical(path), captures)
    return row, config, decisions


def verify_devices(mounts):
    check(set(mounts) == set(STORES) and mounts["bind"]["device"] != mounts["volume"]["device"],
          "expected distinct devices")
    for mount in mounts.values():
        check(type(mount["device"]) is int and mount["device"] >= 0
              and isinstance(mount["filesystem"], str)
              and mount["filesystem"] not in ("", "tmpfs", "ramfs", "overlay"),
              "invalid mount evidence")


def verify(directory):
    specs = registry()
    check(sha256("".join(map(compact, specs)).encode()).hexdigest() == DIGEST, "registry changed")
    names = {s["case"] for s in specs}
    check({p.name for p in directory.iterdir()} == names | {
        "before.json", "after.json", "ingestion.json", "mounts.json", "export.json"},
        "incomplete run")
    environment = _load(directory / "mounts.json")
    mounts = environment["mounts"]
    verify_devices(mounts)
    manifest = _load(directory / "export.json")
    check(set(manifest["ledgers"]) == names, "missing export")
    inputs = _load(directory / "ingestion.json")
    check(len(inputs) == 6, "missing inputs")
    size, intake = 0, 0
    for i, record in enumerate(inputs):
        n = specs[0]["jobs"][i][1] * 1048576
        size += n
        expected = [n, n // 256 * (31806 + 5 * i)]
        check(record["target"] == "ABCDEF"[i] and record["bytes"] == n
              and record["partitions"] == n // 65536 and _same(record["answers"], [expected] * 2),
              "wrong report data")
        for key in ("load_ns", "certify_ns", "compare_ns"):
            check(type(record[key]) is int and record[key] > 0, "invalid intake timing")
            intake += record[key]
    usage = summarize(_load(directory / "before.json"), _load(directory / "after.json"))
    check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64}
          and usage["cpu_delta_usec"] > 0 and not any(usage["memory_events_delta"].values())
          and size <= usage["memory_peak_bytes"] <= 268435456
          and (usage["pids_peak"] is None or usage["pids_peak"] <= 64), "resource limits")
    rows, config, last = [], None, 0
    for pos, spec in enumerate(specs):
        path = directory / spec["case"]
        verify_export(path / "ledger.sqlite", manifest["ledgers"][spec["case"]])
        row, settings, decisions = verified_row(path, spec, mounts[spec["storage"]]["device"])
        if not pos:
            config = settings
        check(row["setup"] >= last and config == settings, "order or SQLite mode changed")
        last = row["end"]
        if pos % 2 == 0:
            reference = decisions
        else:
            check(reference == decisions, "different paired actions, mutations or bytes")
        rows.append(row)
    begin, end = manifest["begin"], manifest["end"]
    check(type(begin) is int and type(end) is int and last <= begin <= end, "export during service")
    return rows, dict(environment=environment, config=config, probes=sum(r["tickets"] + 1 for r in rows),
                      intake_ns=intake, detail_bytes=size, usage=usage, export_ns=end - begin)


def p90(values):
    return sorted(values)[(9 * len(values) + 9) // 10 - 1]


def spread(walls):
    check(len(walls) == REPEATS, "missing repeat")
    center = median(map(Fraction, walls))
    return ceil(p90([abs(t - center) / center for t in walls]) * 1_000_000)


def score(rows):
    totals = defaultdict(Counter)
    cells = defaultdict(lambda: defaultdict(list))
    deltas = defaultdict(lambda: defaultdict(list))
    for i in range(0, len(rows), 2):
        pair = rows[i:i + 2]
        check(len(pair) == 2 and {r["storage"] for r in pair} == set(STORES), "incomplete pair")
        a, b = sorted(pair, key=lambda r: r["storage"])
        name = a["scenario"]
        check(name == b["scenario"] and a["repeat"] == b["repeat"] and a["allowed"] == b["allowed"],
              "mispaired histories")
        for r in pair:
            store = r["storage"]
            stats = totals[store]
            stats.update(cases=1, authorized=r["allowed"].bit_count(), timely=r["timely"].bit_count(),
                         gain=(r["timely"] & ~a["timely"]).bit_count(),
                         loss=(a["timely"] & ~r["timely"]).bit_count(),
                         wall_ns=r["wall_ns"], commit_ns=r["commit_ns"], execute_ns=r["execute_ns"])
            cells[name][store].append(r)
        for group in ("all", pair[0]["storage"] + "_first"):
            deltas[name][group].append({k: a[k] - b[k] for k in COSTS})
    variation, summary, comparisons = {}, {}, {}
    for name in HISTORIES:
        variation[name], summary[name], comparisons[name] = {}, {}, {}
        for store in STORES:
            sample = cells[name][store]
            check([r["repeat"] for r in sample] == list(range(REPEATS)), "missing or reordered repeat")
            walls = [r["wall_ns"] for r in sample]
            variation[name][store] = spread(walls)
            summary[name][store] = dict(
                first=sample[0]["case"], first_ns=walls[0], p90_ns=p90(walls), max_ns=max(walls),
                timely=sum(r["timely"].bit_count() for r in sample),
                authorized=sum(r["allowed"].bit_count() for r in sample),
                median_ns={k: median(r[k] for r in sample) for k in COSTS},
                totals={k: sum(r[k] for r in sample) for k in
                        (*COSTS, "setup_ns", "probe_ns", "cpu_ns", "disk", "tickets", "observations")})
        for order, diffs in deltas[name].items():
            check(len(diffs) == (REPEATS if order == "all" else REPEATS // 2), "unbalanced order")
            comparisons[name][order] = dict(
                pairs=len(diffs), volume_shorter=sum(d["wall_ns"] > 0 for d in diffs),
                median_ns={k: median(d[k] for d in diffs) for k in COSTS})
    return dict(totals=totals, variation_ppm=variation, scenarios=summary,
                bind_minus_volume=comparisons,
                repeatable={s: all(variation[h][s] <= 60_000 for h in HISTORIES) for s in STORES})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--rows", type=Path)
    args = parser.parse_args()
    records, details = verify(args.directory)
    result = score(records)
    if args.rows:
        args.rows.write_text("".join(map(compact, records)))
    print(json.dumps({**details, **result}, indent=2, sort_keys=True))
