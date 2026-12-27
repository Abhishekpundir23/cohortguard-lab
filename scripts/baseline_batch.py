"""Run the separate baseline checks or the frozen matrix, or replay either."""

import argparse
import json
from pathlib import Path
import zipfile

from cohortguard.baseline_audit import verify
from cohortguard.baseline_cases import CHECKS, frozen_matrix, resolve
from cohortguard.baseline_runner import _write
from cohortguard.deadline import check
from cohortguard.temporal_audit import AuditError, audit
from .baseline_container import FULL_ID, IMAGE, ROOT, WATCHDOG, run_container


def manifest(mode):
    if mode == "checks":
        names = CHECKS
        cases = [resolve(name).manifest() for name in names]
    else:
        check(mode == "matrix", "unknown mode")
        cases = frozen_matrix()
        with zipfile.ZipFile(ROOT / "evidence/wall-clock/control.zip") as archive:
            check(json.loads(archive.read("run-001/matrix.json")) == cases, "matrix archive mismatch")
        names = [f"matrix-{i:03}" for i in range(len(cases))]
    return {"mode": mode, "names": list(names), "cases": cases}


def assess(path, name, seen):
    """Never award a completion for an incomplete container or missing audit."""
    plan = resolve(name).plan
    row = {"case": name, "offered": len(plan.offers), "credited": 0, "status": "failed",
           "unscored": [o.task_id for o in plan.offers], "stop": False}
    host = json.loads((path / "host.json").read_text())
    try:
        check(host["case"] == name and host["image"] == IMAGE and host["watchdog_s"] == WATCHDOG,
              "host metadata mismatch")
        if "container_id" in host:
            cid = host["container_id"]
            check(FULL_ID.fullmatch(cid) and cid not in seen, "invalid or reused container")
            seen.add(cid)
        if host["status"] != "ok":
            row["reason"] = f"{host['status']} at {host['stage']} (exit {host['exit_code']})"
            row["stop"] = (not host["cleanup_ok"] or host["exit_code"] == 2
                           or host["status"] == "error" or host["stage"] in ("create", "start"))
            ledger = path / "data/ledger.sqlite"
            if ledger.exists():
                row["partial_ledger"] = audit(ledger)["status"]
                if row["partial_ledger"] != "ok":
                    row["stop"] = True
            return row
        check("container_id" in host and host["cleanup_ok"] and host["stage"] == "exited"
              and not host["timed_out"] and host["exit_code"] == 0 and not host["oom_killed"],
              "inconsistent container outcome")
        result = verify(path / "data", name)
        check(result["audit"]["status"] == "ok", "unexpected dispute")
        check(result["summary"]["offered"] == len(plan.offers), "offered count mismatch")
        row.update(result["summary"], status="ok", unscored=[])
    except (AuditError, KeyError, TypeError, ValueError, OSError) as error:
        row.update(reason=str(error), stop=True)
    return row


def batch(directory, mode=None):
    replay = mode is None
    if replay:
        saved = json.loads((directory / "manifest.json").read_text())
        registry = manifest(saved["mode"])
        check(registry == saved, "changed case registry")
    else:
        registry = manifest(mode)
        directory.mkdir(parents=True, exist_ok=False)
        _write(directory / "manifest.json", registry)

    seen, rows = set(), []
    results = {"mode": registry["mode"], "planned": len(registry["names"]), "cases": rows,
               "complete": False}
    for name in registry["names"]:
        path = directory / name
        if not replay:
            run_container(path, name)
        row = assess(path, name, seen)
        rows.append(row)
        if not replay:
            _write(directory / "summary.json", results)
        if row["stop"]:
            break
    results["complete"] = len(rows) == results["planned"] and not any(r["stop"] for r in rows)
    results["failed"] = sum(r["status"] != "ok" for r in rows)
    if replay:
        check(results == json.loads((directory / "summary.json").read_text()), "different batch results")
    else:
        _write(directory / "summary.json", results)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--checks", type=Path, help="fresh directory for six separate fixtures")
    options.add_argument("--matrix", type=Path, help="fresh directory for all 108 scheduled cases")
    options.add_argument("--verify", type=Path, help="existing batch to replay on this host")
    args = parser.parse_args(argv)
    if args.verify:
        result = batch(args.verify)
    elif args.checks:
        result = batch(args.checks, "checks")
    else:
        result = batch(args.matrix, "matrix")
    print(json.dumps(result, indent=2))
    return 0 if result["complete"] and not result["failed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
