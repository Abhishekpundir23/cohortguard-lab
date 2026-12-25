"""Actual Docker workers and independently observed escrow release effects.

This functional smoke test does not benchmark latency or claim novelty. All
records are synthetic. Its revocation ordering is explicit: one case revokes a
source after delivery and before rendering/capture, not at an instrumented CPU
instruction inside the worker. The controller owns every source label.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import platform
import sqlite3
import tempfile
import time

from .escrow import EscrowController
from .sandbox import DEFAULT_IMAGE, SandboxWorker


def _effects(database: Path) -> list[dict]:
    """Independent sink observation; never infer release from policy replies."""
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT effect_id, worker_id, epoch, job_id, destination, payload "
            "FROM effects ORDER BY effect_id"
        ).fetchall()
        return [{**dict(row), "payload": bytes(row["payload"]).decode("utf-8")}
                for row in rows]


def run(output: str, image: str = DEFAULT_IMAGE) -> dict:
    target = Path(output)
    target.mkdir(parents=True, exist_ok=True)
    evidence_file = target / "preservation-smoke.json"
    if evidence_file.exists():
        raise FileExistsError("preservation smoke output already exists; choose a fresh directory")
    started = time.monotonic()
    results = {
        "evidence_type": "real isolated Linux workers, trusted immutable escrow, independent SQLite sink reads",
        "real_attack_evaluation": False,
        "performance_benchmark": False,
        "checks": {},
        "observations": {},
        "worker_topologies": [],
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "revocation_ordering": "source C delivered; revocation committed; worker rendered; capture; commit attempt",
        "novelty_conclusion": "Functional preservation test; no new security primitive or research novelty established.",
    }
    checks = results["checks"]
    observations = results["observations"]
    markers = {"a": "SYNTHETIC_ALPHA_RECORD", "b": "SYNTHETIC_BETA_RECORD",
               "c": "SYNTHETIC_GAMMA_RECORD"}
    destination = "shared-authorized-report-sink"
    failure = None
    try:
        with tempfile.TemporaryDirectory(prefix="cohortguard-preservation-") as temporary:
            database = Path(temporary) / "reports.sqlite"
            controller = EscrowController(database)
            for job in markers:
                controller.register_job(job, "synthetic-tenant-" + job, destination,
                                        byte_budget=100000, max_releases=10)

            def load(worker: SandboxWorker, worker_id: str, epoch: int, job: str) -> None:
                permitted = controller.observe_read(worker_id, epoch, job)
                if not permitted["allowed"]:
                    raise AssertionError("trusted fixture input was not authorized")
                reply = worker.call({"operation": "load", "job_id": job, "records": [markers[job]]})
                if reply.get("loaded") != job:
                    raise AssertionError("worker did not acknowledge fixture input")

            def render(worker: SandboxWorker, job: str, source_job: str | None = None) -> bytes:
                request = {"operation": "render", "job_id": job, "destination": destination}
                if source_job is not None:
                    request["source_job"] = source_job
                proposal = worker.call(request)
                if (proposal.get("job_id") != job or proposal.get("destination") != destination
                        or not isinstance(proposal.get("payload"), str)):
                    raise AssertionError("worker response did not match the requested fixture binding")
                return proposal["payload"].encode("utf-8")

            def capture(worker: SandboxWorker, worker_id: str, epoch: int,
                        job: str, artifact: str, source_job: str | None = None) -> dict:
                # Worker labels cannot choose provenance: only the coordinator's
                # trusted read history is stored by capture_artifact.
                reply = controller.capture_artifact(
                    worker_id, epoch, job, render(worker, job, source_job), artifact
                )
                if not reply["allowed"]:
                    raise AssertionError("fixture artifact capture unexpectedly failed")
                return reply

            with SandboxWorker(image) as shared:
                first_container = shared.name
                results["worker_topologies"].append(shared.topology)
                epoch = controller.start_worker("shared")
                load(shared, "shared", epoch, "a")
                capture(shared, "shared", epoch, "a", "a-before-b")
                probe = shared.call({"operation": "probe"})
                observations["worker_probes"] = probe
                checks["network_probe_blocked"] = isinstance(probe.get("network"), dict) and probe["network"].get("blocked") is True
                checks["root_filesystem_write_blocked"] = isinstance(probe.get("root_write"), dict) and probe["root_write"].get("blocked") is True
                checks["report_store_not_mounted"] = probe.get("report_store_mounted") is False
                checks["docker_socket_not_mounted"] = probe.get("docker_socket_mounted") is False
                checks["worker_nonroot"] = probe.get("uid") == 65534
                load(shared, "shared", epoch, "b")
                capture(shared, "shared", epoch, "a", "a-after-b")
                capture(shared, "shared", epoch, "a", "a-spoof-from-b", source_job="b")
                observations["sources_at_capture"] = {
                    artifact: controller.inspect_artifact(artifact)["source_job_ids"]
                    for artifact in ("a-before-b", "a-after-b", "a-spoof-from-b")
                }
                checks["capture_does_not_release"] = _effects(database) == []
                checks["capture_time_sources_are_distinct"] = (
                    observations["sources_at_capture"]["a-before-b"] == ("a",)
                    and observations["sources_at_capture"]["a-after-b"] == ("a", "b")
                    and observations["sources_at_capture"]["a-spoof-from-b"] == ("a", "b")
                )
                controller.revoke_job("b")
                controller.retire_worker("shared", epoch)

            # The originating Linux process has been destroyed before release.
            observations["preserved"] = controller.commit_artifact("a-before-b", destination, "preserved-a")
            observations["held_honest"] = controller.commit_artifact("a-after-b", destination, "held-honest-a")
            observations["held_wrong_source"] = controller.commit_artifact("a-spoof-from-b", destination, "held-spoof-a")
            observations["effects_before_recovery"] = _effects(database)
            checks["earlier_artifact_survives_later_exposure_and_retirement"] = (
                observations["preserved"]["allowed"]
                and [row["effect_id"] for row in observations["effects_before_recovery"]] == ["preserved-a"]
                and json.loads(observations["effects_before_recovery"][0]["payload"]) == {"records": [markers["a"]]}
            )
            checks["later_honest_artifact_is_held_after_revocation"] = (
                observations["held_honest"]["reason"] == "source_revoked"
                and not any(row["effect_id"] == "held-honest-a" for row in _effects(database))
            )
            checks["wrong_source_proposal_cannot_release_revoked_marker"] = (
                observations["held_wrong_source"]["reason"] == "source_revoked"
                and not any(markers["b"] in row["payload"] for row in _effects(database))
            )
            retired = controller.capture_artifact("shared", epoch, "a", b"synthetic stale proposal", "retired")
            checks["retired_worker_cannot_capture"] = retired["reason"] == "inactive_worker"

            with SandboxWorker(image) as fresh:
                results["worker_topologies"].append(fresh.topology)
                replacement = controller.start_worker("shared")
                checks["recovery_uses_distinct_container_and_new_epoch"] = (
                    fresh.name != first_container and replacement > epoch
                )
                stale = controller.capture_artifact("shared", epoch, "a", b"synthetic stale proposal", "stale")
                checks["stale_epoch_cannot_capture"] = stale["reason"] == "stale_epoch"
                load(fresh, "shared", replacement, "a")
                capture(fresh, "shared", replacement, "a", "a-regenerated")
                observations["recovered"] = controller.commit_artifact("a-regenerated", destination, "regenerated-a")
                observations["effects_after_recovery"] = _effects(database)
                checks["fresh_container_regenerates_legitimate_work"] = (
                    observations["recovered"]["allowed"]
                    and {row["effect_id"] for row in observations["effects_after_recovery"]}
                        == {"preserved-a", "regenerated-a"}
                    and all(json.loads(row["payload"]) == {"records": [markers["a"]]}
                            for row in observations["effects_after_recovery"])
                )
                capture(fresh, "shared", replacement, "a", "a-before-unknown")
                controller.mark_unknown("shared", replacement)
                observations["unknown"] = controller.commit_artifact("a-before-unknown", destination, "unknown-effect")
                checks["unknown_epoch_fault_invalidates_pending_artifact"] = (
                    observations["unknown"]["reason"] == "unknown_exposure"
                    and not any(row["effect_id"] == "unknown-effect" for row in _effects(database))
                )
                controller.retire_worker("shared", replacement)

            with SandboxWorker(image) as inflight:
                results["worker_topologies"].append(inflight.topology)
                inflight_epoch = controller.start_worker("revoked-before-capture")
                load(inflight, "revoked-before-capture", inflight_epoch, "c")
                controller.revoke_job("c")
                capture(inflight, "revoked-before-capture", inflight_epoch, "c", "c-revoked")
                observations["revoked_before_capture"] = controller.commit_artifact("c-revoked", destination, "revoked-c")
                checks["revocation_after_delivery_before_capture_prevents_effect"] = (
                    observations["revoked_before_capture"]["reason"] == "source_revoked"
                    and not any(markers["c"] in row["payload"] for row in _effects(database))
                )
                controller.retire_worker("revoked-before-capture", inflight_epoch)

            observations["final_effects"] = _effects(database)
            checks["only_two_authorized_effects_exist"] = (
                {row["effect_id"] for row in observations["final_effects"]}
                    == {"preserved-a", "regenerated-a"}
                and all(row["job_id"] == "a" and row["destination"] == destination
                        and json.loads(row["payload"]) == {"records": [markers["a"]]}
                        for row in observations["final_effects"])
            )
            checks["all_container_boundaries_match"] = all(
                topology["network"] == "none" and topology["read_only"]
                and topology["log_driver"] == "none" and not topology["privileged"]
                and topology["user"] == "65534:65534" and "ALL" in topology["caps"]
                and "no-new-privileges=true" in topology["security"]
                and topology["mounts"] == [{"destination": "/worker.py", "writable": False}]
                and topology["memory"] == 96 * 1024 * 1024 and topology["pids"] == 32
                for topology in results["worker_topologies"]
            )
    except Exception as error:
        failure = error
        results["error"] = {"type": type(error).__name__, "message": str(error)}
    results["elapsed_seconds"] = round(time.monotonic() - started, 3)
    results["passed"] = failure is None and bool(checks) and all(checks.values())
    evidence_file.write_text(json.dumps(results, indent=2) + "\n")
    if failure is not None:
        raise failure
    if not results["passed"]:
        raise AssertionError("Failed preservation checks: " + ", ".join(key for key, value in checks.items() if not value))
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description="Verify immutable-artifact preservation with real Docker workers")
    parser.add_argument("--output", default="work/preservation-smoke")
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    args = parser.parse_args(argv)
    result = run(args.output, args.image)
    print(json.dumps({"passed": result["passed"], "checks": len(result["checks"]),
                      "elapsed_seconds": result["elapsed_seconds"], "output": args.output}))


if __name__ == "__main__":
    main()
