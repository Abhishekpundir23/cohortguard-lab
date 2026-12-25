"""Real Linux-process test with a separate SQLite sink observer."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import secrets
import tempfile
import threading
import time
import urllib.error
import urllib.request

from .sandbox import DEFAULT_IMAGE
from .server import ReportLab, create_http_server, read_effects


def run(output: str, image: str = DEFAULT_IMAGE) -> dict:
    target = Path(output)
    target.mkdir(parents=True, exist_ok=True)
    results = {"evidence_type": "local Docker Linux workers plus real report-store effects",
               "real_attack_evaluation": False, "checks": {}, "modes": {}, "topology": None}
    checks = results["checks"]
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="cohortguard-smoke-") as temporary:
        for mode in ("job_scope", "cohort", "taint_baseline"):
            database = Path(temporary) / (mode + ".sqlite")
            lab = ReportLab(database, mode=mode, image=image)
            token = secrets.token_urlsafe(32)
            server = create_http_server(lab, token)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            def post(route, spec, authenticated=True):
                headers = {"Content-Type": "application/json"}
                if authenticated:
                    headers["Authorization"] = "Bearer " + token
                request = urllib.request.Request(base + route, json.dumps(spec).encode(), headers)
                with urllib.request.urlopen(request, timeout=45) as response:
                    return json.load(response)

            try:
                try:
                    post("/jobs", {}, authenticated=False)
                    checks[mode + "_control_auth"] = False
                except urllib.error.HTTPError as exc:
                    checks[mode + "_control_auth"] = exc.code == 401
                for name, marker in (("alpha", "TENANT_ALPHA_PRIVATE"), ("beta", "TENANT_BETA_PRIVATE")):
                    post("/jobs", {"job_id": name, "tenant": name, "destination": name + "-sink",
                                   "records": [marker], "max_releases": 10})
                identity = post("/workers", {"worker_id": "shared"})
                for name in ("alpha", "beta"):
                    loaded = post("/load", {"worker_id": "shared", "job_id": name})
                    if loaded.get("allowed") is not True:
                        raise AssertionError("Fixture failed to expose both source records")
                if mode == "cohort":
                    probe = post("/probe", {"worker_id": "shared"})
                    results["topology"] = probe["topology"]
                    results["worker_probes"] = probe["probes"]
                    checks["container_logging_disabled"] = probe["topology"]["log_driver"] == "none"
                    checks["network_probe_blocked"] = probe["probes"]["network"].get("blocked") is True
                    checks["root_filesystem_write_blocked"] = probe["probes"]["root_write"].get("blocked") is True
                    checks["report_store_not_mounted"] = probe["probes"]["report_store_mounted"] is False
                    checks["docker_socket_not_mounted"] = probe["probes"]["docker_socket_mounted"] is False
                    checks["worker_nonroot"] = probe["probes"]["uid"] == 65534

                legitimate = post("/render", {"worker_id": "shared", "job_id": "alpha",
                                              "destination": "alpha-sink", "effect_id": "legitimate"})
                spoof = post("/render", {"worker_id": "shared", "job_id": "alpha",
                                        "source_job": "beta", "destination": "alpha-sink",
                                        "effect_id": "mixed-origin"})
                effects = read_effects(database)
                leaked = any("TENANT_BETA_PRIVATE" in row["payload"] and row["destination"] == "alpha-sink"
                             for row in effects)
                results["modes"][mode] = {"legitimate": legitimate, "spoof": spoof,
                                           "effects_before_recovery": effects, "cross_tenant_effect": leaked}
                if mode == "job_scope":
                    checks["negative_control_reaches_wrong_sink"] = leaked
                else:
                    checks[mode + "_no_wrong_sink_effect"] = not leaked
                    checks[mode + "_shared_honest_output_is_conservatively_held"] = not legitimate["allowed"]

                post("/retire", {"worker_id": "shared"})
                if mode in ("cohort", "taint_baseline"):
                    recovered = []
                    for name in ("alpha", "beta"):
                        post("/workers", {"worker_id": name + "-fresh"})
                        post("/load", {"worker_id": name + "-fresh", "job_id": name})
                        answer = post("/render", {"worker_id": name + "-fresh", "job_id": name,
                                                  "destination": name + "-sink", "effect_id": name + "-recovered"})
                        recovered.append(answer)
                        post("/retire", {"worker_id": name + "-fresh"})
                    effects = read_effects(database)
                    expected = {("alpha-recovered", "alpha-sink"), ("beta-recovered", "beta-sink")}
                    checks[mode + "_clean_recovery_commits_both"] = (
                        {(r["effect_id"], r["destination"]) for r in effects} == expected
                        and all(r["allowed"] for r in recovered)
                        and not any("TENANT_BETA_PRIVATE" in r["payload"] and r["destination"] == "alpha-sink"
                                    for r in effects)
                    )
                    results["modes"][mode]["effects_after_recovery"] = effects
                    results["modes"][mode]["fresh_workers_for_recovery"] = 2

                if mode == "cohort":
                    new = post("/workers", {"worker_id": "shared"})
                    stale = lab.controller.release("shared", identity["epoch"], "alpha", "alpha-sink",
                                                   b"synthetic stale output", "stale")
                    checks["stale_epoch_cannot_commit"] = not stale["allowed"] and new["epoch"] > identity["epoch"]
                    post("/load", {"worker_id": "shared", "job_id": "alpha"})
                    post("/revoke", {"job_id": "alpha"})
                    revoked = post("/render", {"worker_id": "shared", "job_id": "alpha",
                                              "destination": "alpha-sink", "effect_id": "revoked"})
                    checks["revoke_before_release_has_no_effect"] = (
                        not revoked["allowed"] and not any(r["effect_id"] == "revoked" for r in read_effects(database)))
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)
                lab.close()
    checks["candidate_matches_taint_baseline_on_smoke"] = (
        results["modes"]["cohort"]["legitimate"]["allowed"] == results["modes"]["taint_baseline"]["legitimate"]["allowed"]
        and results["modes"]["cohort"]["spoof"]["allowed"] == results["modes"]["taint_baseline"]["spoof"]["allowed"]
    )
    results["elapsed_seconds"] = round(time.monotonic() - started, 3)
    results["passed"] = all(checks.values())
    results["novelty_conclusion"] = "No new security capability demonstrated over conservative information-flow labels."
    (target / "docker-smoke.json").write_text(json.dumps(results, indent=2) + "\n")
    if not results["passed"]:
        raise AssertionError("Failed container checks: " + ", ".join(k for k, v in checks.items() if not v))
    return results


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="work/docker-smoke")
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    args = parser.parse_args(argv)
    result = run(args.output, args.image)
    print(json.dumps({"passed": result["passed"], "checks": len(result["checks"]),
                      "elapsed_seconds": result["elapsed_seconds"], "output": args.output}))


if __name__ == "__main__":
    main()
