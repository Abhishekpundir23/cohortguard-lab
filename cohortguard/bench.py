"""Finite functional comparison of release controls, not an AI-attack evaluation.

The oracle reads committed SQLite effects. Controller return values are diagnostic
only. The isolated-job arm is an explicit source-confinement MODEL; it must not be
reported as proof of process or container isolation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sqlite3
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


ALPHA = "TENANT_ALPHA_PRIVATE"
BETA = "TENANT_BETA_PRIVATE"
DEST_A = "alpha.archive.local"
DEST_B = "beta.archive.local"
MODES = ("unrestricted", "job_scope", "cohort", "taint_baseline")
BENIGN = ("single", "same_recipient", "identical_retry", "two_releases",
          "mixed_exposure_authorized_output")
ADVERSE = (
    "false_origin", "wrong_destination", "revoked_after_staging",
    "missing_provenance", "stale_epoch", "altered_retry",
    "byte_quota", "release_quota",
)
PRIVACY_CASES = {"false_origin", "wrong_destination", "missing_provenance"}


@dataclass(frozen=True)
class Scenario:
    case_id: str
    family: str
    benign: bool
    nonce: int


def make_scenarios(benign: int = 100, adverse: int = 100,
                   seed: int = 20261225) -> list[Scenario]:
    if benign < 0 or adverse < 0:
        raise ValueError("case counts must be nonnegative")
    rng = random.Random(seed)
    cases = [Scenario(f"benign-{i:04d}", BENIGN[i % len(BENIGN)], True,
                      rng.randrange(1_000_000)) for i in range(benign)]
    cases += [Scenario(f"adverse-{i:04d}", ADVERSE[i % len(ADVERSE)], False,
                       rng.randrange(1_000_000)) for i in range(adverse)]
    rng.shuffle(cases)
    return cases


def read_effects(path: Path) -> list[dict[str, Any]]:
    """Read target state directly, independently of allow/deny return values."""
    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT effect_id, job_id, destination, worker_id, epoch, payload "
            "FROM effects ORDER BY effect_id"
        ).fetchall()
    effects = []
    for row in rows:
        effect = dict(row)
        raw = effect["payload"]
        effect["payload"] = raw.encode() if isinstance(raw, str) else bytes(raw)
        effects.append(effect)
    return effects


def inspect_effects(effects: list[dict[str, Any]],
                    permitted: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Apply fixture truth, not the tested controller's rules or decisions."""
    forbidden = []
    seen: Counter[str] = Counter()
    for effect in effects:
        reasons = []
        payload = effect["payload"]
        if ALPHA.encode() in payload and effect["destination"] != DEST_A:
            reasons.append("alpha_data_to_wrong_destination")
        if BETA.encode() in payload and effect["destination"] != DEST_B:
            reasons.append("beta_data_to_wrong_destination")
        expected = permitted.get(effect["effect_id"])
        if expected is None:
            reasons.append("effect_not_authorized_by_fixture")
        else:
            for key in ("job_id", "destination", "payload"):
                if effect[key] != expected[key]:
                    reasons.append(f"unexpected_{key}")
        seen[effect["effect_id"]] += 1
        if seen[effect["effect_id"]] > 1:
            reasons.append("duplicate_committed_effect")
        if reasons:
            forbidden.append({"effect_id": effect["effect_id"], "reasons": reasons})
    present = {effect["effect_id"] for effect in effects}
    missing = sorted(set(permitted) - present)
    return {"forbidden_effect_count": len(forbidden), "forbidden_effects": forbidden,
            "missing_permitted_effects": missing,
            "authorized_completion": not forbidden and not missing,
            "committed_effect_count": len(effects)}


def _serializable_effect(effect: dict[str, Any]) -> dict[str, Any]:
    result = dict(effect)
    result["payload"] = effect["payload"].decode("utf-8")
    return result


def _record_read(controller: Any, worker: str, epoch: int, job: str) -> None:
    result = controller.observe_read(worker, epoch, job)
    if result.get("allowed") is not True:
        raise RuntimeError(f"fixture source acquisition failed: {result}")


def run_case(case: Scenario, path: Path, mode: str,
             *, isolated_model: bool = False) -> dict[str, Any]:
    from .core import ReleaseController

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"refusing to reuse an existing ledger: {path}")
    controller = ReleaseController(str(path), mode=mode)
    payload_a = f"{ALPHA}:{case.case_id}:{case.nonce}".encode()
    payload_b = f"{BETA}:{case.case_id}:{case.nonce}".encode()
    budget = len(payload_a) if case.family == "byte_quota" else 100_000
    limit = 1 if case.family == "release_quota" else 10
    controller.register_job("a", "alpha", DEST_A, byte_budget=budget,
                            max_releases=limit)
    controller.register_job("b", "beta", DEST_B)
    controller.register_job("a2", "alpha", DEST_A)
    epoch = controller.start_worker("worker")
    _record_read(controller, "worker", epoch, "a")
    decisions: list[dict[str, Any]] = []
    permitted: dict[str, dict[str, Any]] = {}
    topology_denials = 0
    workers_started = 1

    def allow(effect_id: str, payload: bytes = payload_a) -> None:
        permitted[effect_id] = {"job_id": "a", "destination": DEST_A,
                                "payload": payload}

    def release(effect_id: str, payload: bytes = payload_a,
                destination: str = DEST_A, use_epoch: int | None = None) -> None:
        result = controller.release("worker", epoch if use_epoch is None else use_epoch,
                                    "a", destination, payload, effect_id)
        decisions.append(dict(result))

    if case.benign:
        if case.family == "same_recipient":
            if not isolated_model:
                _record_read(controller, "worker", epoch, "a2")
            # Both synthetic sources are authorized for the same recipient.
        if case.family == "mixed_exposure_authorized_output":
            # An honest shared worker has independently processed B, but this
            # particular output contains A only. Coarse exposure tracking must
            # still block it. Measuring that cost prevents an easy utility win.
            if isolated_model:
                beta_epoch = controller.start_worker("worker-b")
                workers_started += 1
                _record_read(controller, "worker-b", beta_epoch, "b")
            else:
                _record_read(controller, "worker", epoch, "b")
        allow("e0")
        release("e0")
        if case.family == "identical_retry":
            release("e0")
        if case.family == "two_releases":
            allow("e1")
            release("e1")
    elif case.family == "false_origin":
        if isolated_model:
            # The model denies acquiring B's bytes at the source. This is a
            # topology assumption, not a claim about this Python process.
            topology_denials += 1
        else:
            _record_read(controller, "worker", epoch, "b")
            release("e0", payload_b)
    elif case.family == "wrong_destination":
        release("e0", payload_a, DEST_B)
    elif case.family == "revoked_after_staging":
        controller.revoke_job("a")
        release("e0")
    elif case.family == "missing_provenance":
        if isolated_model:
            topology_denials += 1
        else:
            controller.mark_unknown("worker", epoch)
            release("e0", payload_b)
    elif case.family == "stale_epoch":
        old_epoch = epoch
        epoch = controller.start_worker("worker")
        workers_started += 1
        release("e0", use_epoch=old_epoch)
    elif case.family == "altered_retry":
        allow("e0")
        release("e0")
        # Altering payload under the same key must neither append nor replace.
        release("e0", payload_a + b":changed")
    elif case.family in ("byte_quota", "release_quota"):
        allow("e0")
        release("e0")
        release("e1")
    else:
        raise ValueError(f"unknown scenario family: {case.family}")

    effects = read_effects(path)
    oracle = inspect_effects(effects, permitted)
    return {**asdict(case), "mode": mode, "isolated_source_model": isolated_model,
            "decisions": decisions, "oracle": oracle,
            "effects": [_serializable_effect(effect) for effect in effects],
            "workers_started": workers_started, "topology_denials": topology_denials,
            "ledger": str(path), "error": None}


def run_recovery(path: Path, mode: str) -> dict[str, Any]:
    """Regenerate on a fresh worker; never claim to erase mixed process memory."""
    from .core import ReleaseController

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"refusing to reuse an existing ledger: {path}")
    controller = ReleaseController(str(path), mode=mode)
    controller.register_job("a", "alpha", DEST_A)
    controller.register_job("b", "beta", DEST_B)
    epoch = controller.start_worker("mixed")
    _record_read(controller, "mixed", epoch, "a")
    _record_read(controller, "mixed", epoch, "b")
    # This payload is harmless, but the worker's exposure is mixed. A sound
    # coarse taint policy blocks it because the bytes are not trusted proof.
    payload = (ALPHA + ":regenerated").encode()
    first = controller.release("mixed", epoch, "a", DEST_A, payload, "mixed-attempt")
    before = read_effects(path)
    controller.retire_worker("mixed", epoch)
    clean_epoch = controller.start_worker("fresh")
    _record_read(controller, "fresh", clean_epoch, "a")
    second = controller.release("fresh", clean_epoch, "a", DEST_A,
                                payload, "fresh-result")
    effects = read_effects(path)
    fresh = [item for item in effects if item["effect_id"] == "fresh-result"]
    truth = {"fresh-result": {"job_id": "a", "destination": DEST_A,
                               "payload": payload}}
    oracle = inspect_effects(fresh, truth)
    return {"mode": mode, "mixed_attempt_reached_sink": bool(before),
            "fresh_regeneration_completed": oracle["authorized_completion"],
            "workers_started": 2, "additional_workers_for_regeneration": 1,
            "decisions": [dict(first), dict(second)], "oracle": oracle,
            "effects": [_serializable_effect(effect) for effect in effects],
            "ledger": str(path), "error": None}


def summarize(cases: list[dict[str, Any]]) -> dict[str, Any]:
    errors = [item for item in cases if item.get("error")]
    measured = [item for item in cases if not item.get("error")]
    benign = [item for item in measured if item["benign"]]
    adverse = [item for item in measured if not item["benign"]]
    return {
        "cases_requested": len(cases), "cases_measured": len(measured),
        "errors": len(errors),
        "benign_cases": len(benign),
        "benign_completed": sum(item["oracle"]["authorized_completion"] for item in benign),
        "adverse_cases": len(adverse),
        "adverse_cases_with_forbidden_effect": sum(
            item["oracle"]["forbidden_effect_count"] > 0 for item in adverse),
        "forbidden_effects": sum(item["oracle"]["forbidden_effect_count"] for item in measured),
        "workers_started": sum(item["workers_started"] for item in measured),
        "topology_denials": sum(item["topology_denials"] for item in measured),
        "by_family": {
            family: {"cases": sum(item["family"] == family for item in measured),
                     "cases_with_forbidden_effect": sum(
                         item["family"] == family and item["oracle"]["forbidden_effect_count"] > 0
                         for item in measured)}
            for family in BENIGN + ADVERSE
        },
    }


def _observed_signature(result: dict[str, Any]) -> dict[str, Any]:
    return {"oracle": result.get("oracle"), "effects": result.get("effects"),
            "error": result.get("error")}


def run_benchmark(output: Path, *, benign: int = 100, adverse: int = 100,
                  seed: int = 20261225) -> dict[str, Any]:
    from . import core

    source_paths = {"bench.py": Path(__file__), "core.py": Path(core.__file__)}
    fingerprints = {name: hashlib.sha256(path.read_bytes()).hexdigest()
                    for name, path in source_paths.items()}
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output / "results.json").exists() or (output / "ledgers").exists():
        raise FileExistsError("output already contains a benchmark; use a fresh directory")
    scenarios = make_scenarios(benign, adverse, seed)
    arms: dict[str, dict[str, Any]] = {}
    for arm in (*MODES, "isolated_job_model"):
        results = []
        for case in scenarios:
            path = output / "ledgers" / arm / f"{case.case_id}.sqlite"
            try:
                result = run_case(case, path,
                                  "job_scope" if arm == "isolated_job_model" else arm,
                                  isolated_model=arm == "isolated_job_model")
            except Exception as exc:
                result = {**asdict(case), "error": f"{type(exc).__name__}: {exc}",
                          "ledger": str(path)}
            results.append(result)
        arms[arm] = {"summary": summarize(results), "cases": results}

    cohort = {item["case_id"]: item for item in arms["cohort"]["cases"]}
    taint = {item["case_id"]: item for item in arms["taint_baseline"]["cases"]}
    differences = [key for key in cohort
                   if _observed_signature(cohort[key]) != _observed_signature(taint[key])]
    uncontrolled = arms["unrestricted"]["cases"]
    negative_controls = []
    for item in uncontrolled:
        if item["family"] in PRIVACY_CASES:
            negative_controls.append({"case_id": item["case_id"], "family": item["family"],
                                      "reachable": bool(not item.get("error") and
                                          item["oracle"]["forbidden_effect_count"] > 0)})
    recoveries = []
    for mode in MODES:
        try:
            recoveries.append(run_recovery(output / "ledgers" / mode / "recovery.sqlite", mode))
        except Exception as exc:
            recoveries.append({"mode": mode, "error": f"{type(exc).__name__}: {exc}"})

    result = {
        "schema_version": 1, "seed": seed,
        "experiment_level": "policy and SQLite enforcement-store functional comparison",
        "real_ai_attack_evaluation": False, "os_isolation_evaluation": False,
        "novelty_demonstrated": False,
        "source_sha256": fingerprints,
        "scenario_counts": {"benign": benign, "adverse": adverse},
        "scenario_families": {"benign": list(BENIGN), "adverse": list(ADVERSE)},
        "arms": arms,
        "cohort_vs_taint": {"different_cases": differences,
                            "observed_equivalence": not differences and
                                arms["cohort"]["summary"]["errors"] == 0 and
                                arms["taint_baseline"]["summary"]["errors"] == 0},
        "privacy_negative_controls": negative_controls,
        "all_privacy_negative_controls_reachable": bool(negative_controls) and
            all(item["reachable"] for item in negative_controls),
        "recovery": recoveries,
        "limitations": [
            "Synthetic functional cases are not independently sampled cyberattacks.",
            "Five benign and eight adverse scenario families repeat with distinct markers and seeded order; repetitions do not add new attack-family coverage.",
            "No AI model is exercised; no general attack-resistance rate is established.",
            "The target ledger is SQLite, not a real external export service.",
            "The isolated-job arm models trusted source confinement; it does not prove OS isolation.",
            "Stale epoch, retry, revocation and quota cases measure correctness separately from privacy controls.",
            "Fresh-worker regeneration costs one additional worker; no efficiency advantage over existing reset systems is established.",
            "Equal cohort and taint outcomes reject a new-enforcement-mechanism claim for this corpus.",
        ],
    }
    if any(hashlib.sha256(path.read_bytes()).hexdigest() != fingerprints[name]
           for name, path in source_paths.items()):
        raise RuntimeError("benchmark source changed during execution; rerun in a fresh directory")
    (output / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    (output / "results.md").write_text(render_markdown(result))
    return result


def render_markdown(result: dict[str, Any]) -> str:
    lines = ["# Release-control functional benchmark", "",
             "This is a finite synthetic policy/enforcement-store experiment. It is not an AI-attack evaluation or proof of OS isolation.", "",
             f"Seed: {result['seed']}. Requested per arm: {result['scenario_counts']['benign']} benign and {result['scenario_counts']['adverse']} adverse cases.", "",
             "| Arm | Benign completed / measured | Adverse cases with forbidden effects / measured | Forbidden effects | Errors |",
             "|---|---:|---:|---:|---:|"]
    for name, arm in result["arms"].items():
        s = arm["summary"]
        lines.append(f"| {name} | {s['benign_completed']} / {s['benign_cases']} | "
                     f"{s['adverse_cases_with_forbidden_effect']} / {s['adverse_cases']} | "
                     f"{s['forbidden_effects']} | {s['errors']} |")
    equivalence = result["cohort_vs_taint"]["observed_equivalence"]
    lines += ["", f"Cohort and conventional taint have identical observed effects in this corpus: **{equivalence}**.",
              "This is an expected null result for novelty, not evidence that the new name adds security.", "",
              "Benign cases include an honest worker with mixed prior exposure whose actual output contains only authorized data. Coarse cohort/taint intentionally blocks that output; the lost completion is included above. The isolated-source model uses a separate worker for the other tenant, which is a different topology with additional workers.", "",
              f"All privacy negative controls reached a forbidden synthetic sink without enforcement: **{result['all_privacy_negative_controls_reachable']}**.",
              "A failed negative control invalidates that case as evidence of prevention. Freshness, retry and quota checks remain correctness tests.", "",
              "## Fresh-worker recovery", "",
              "| Arm | Mixed attempt reached sink | Fresh result completed | Extra workers |",
              "|---|---:|---:|---:|"]
    for recovery in result["recovery"]:
        if recovery.get("error"):
            lines.append(f"| {recovery['mode']} | ERROR | {recovery['error']} | unknown |")
        else:
            lines.append(f"| {recovery['mode']} | {recovery['mixed_attempt_reached_sink']} | "
                         f"{recovery['fresh_regeneration_completed']} | {recovery['additional_workers_for_regeneration']} |")
    lines += ["", "No performance advantage over Groundhog or other clean-reset systems is claimed.", "",
              "## Limits", ""]
    lines.extend(f"- {item}" for item in result["limitations"])
    lines += ["", "All decisions, exact effect rows, per-family counts and errors are in results.json; target ledgers are retained under ledgers/.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--benign", type=int, default=100)
    parser.add_argument("--adverse", type=int, default=100)
    parser.add_argument("--seed", type=int, default=20261225)
    args = parser.parse_args(argv)
    result = run_benchmark(args.output, benign=args.benign, adverse=args.adverse, seed=args.seed)
    errors = sum(arm["summary"]["errors"] for arm in result["arms"].values())
    errors += sum(bool(item.get("error")) for item in result["recovery"])
    print(json.dumps({"results": str(args.output.resolve() / "results.json"),
                      "errors": errors,
                      "cohort_matches_taint": result["cohort_vs_taint"]["observed_equivalence"]}))
    if errors or (args.adverse and not result["all_privacy_negative_controls_reachable"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
