"""Run one predetermined CohortGuard case under an external Docker watchdog.

The host controls container creation, start, wait and removal independently.
The status here describes execution only. Scoring requires a separate audit.
"""

import argparse
import json
from pathlib import Path
import re
import subprocess
import time
import uuid


ROOT = Path(__file__).resolve().parents[1]
IMAGE = "sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704"
WATCHDOG = 60
CASE = re.compile(r"check-(?:exec|fork)-(?:reactive|affinity|edf)|matrix-(?:0[0-9]{2}|10[0-7])")
FULL_ID = re.compile("[a-f0-9]{64}")


def _create(directory, case, name):
    options = [
        "create", "--pull=never", "--init", "--name", name,
        "--label", "cohortguard.lab=true", "--label", "cohortguard.run=" + name,
        "--network", "none", "--read-only", "--log-driver", "none", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges=true", "--pids-limit", "64",
        "--memory", "256m", "--cpus", "1",
    ]
    for package in ("cohortguard", "tests", "scripts"):
        options.extend(["--mount", f"type=bind,src={ROOT / package},dst=/app/{package},readonly"])
    # Keep streams even with daemon logging disabled. The shell program is
    # fixed and the validated case is passed as a separate positional argument.
    return options + [
        "--mount", f"type=bind,src={directory},dst=/out",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m", "--workdir", "/app", IMAGE,
        "sh", "-c", 'exec python -B -m cohortguard.baseline_runner --case "$1" '
        '--output /out/data >/out/stdout.log 2>/out/stderr.log', "baseline", case,
    ]


def _docker(log, *args, timeout=20):
    result = subprocess.run(["docker", "container", *args], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=log, text=True, timeout=timeout,
                            check=True)
    return result.stdout.strip()


def _remove(log, name, container):
    # Creation may have timed out after Docker allocated a container. In that
    # case require both the unique run label and a full ID before cleanup.
    if container is None:
        identity = _docker(log, "inspect", "--format",
                           '{{.Id}} {{index .Config.Labels "cohortguard.run"}}', name, timeout=5)
        container, _, label = identity.partition(" ")
        if label != name or not FULL_ID.fullmatch(container):
            raise ValueError("could not establish container ownership")
    _docker(log, "rm", "--force", container, timeout=10)


def _save(directory, report):
    partial = directory / "host.partial"
    partial.write_text(json.dumps(report, indent=2) + "\n")
    partial.replace(directory / "host.json")


def run_container(directory: Path, case: str) -> dict:
    """Return host status for one fresh case. Retain failures and never retry."""
    if not CASE.fullmatch(case):
        raise ValueError("unknown baseline case")
    directory = Path(directory).absolute()
    if "," in str(directory) or "," in str(ROOT):
        raise ValueError("commas are unsupported in Docker mount paths")
    directory.mkdir(parents=True, exist_ok=False)
    for filename in ("stdout.log", "stderr.log"):
        (directory / filename).touch(exist_ok=False)
    name = "cohortguard-" + uuid.uuid4().hex
    report = {"case": case, "name": name, "image": IMAGE, "watchdog_s": WATCHDOG,
              "status": "incomplete", "exit_code": None, "timed_out": False,
              "cleanup_ok": False, "stage": "create"}
    _save(directory, report)
    container = None
    with (directory / "docker.log").open("xb") as log:
        try:
            created = _docker(log, *_create(directory, case, name), timeout=30)
            if not FULL_ID.fullmatch(created):
                raise ValueError("Docker did not return a full ID")
            container = created
            report.update(container_id=container, stage="start")
            _save(directory, report)
            begin = time.monotonic_ns()
            _docker(log, "start", container)
            started = time.monotonic_ns()
            report.update(start_call_ns=started - begin, stage="wait")
            _save(directory, report)
            # Bound the entire wait from the host-observed successful start,
            # including time spent recording that start on the host filesystem.
            remaining = WATCHDOG - (time.monotonic_ns() - started) / 1e9
            if remaining <= 0:
                raise subprocess.TimeoutExpired("docker container wait", WATCHDOG)
            code = _docker(log, "wait", container, timeout=remaining)
            if not code.isdecimal():
                raise ValueError("invalid container exit status")
            report.update(wait_ns=time.monotonic_ns() - started, exit_code=int(code), stage="inspect")
            state = _docker(log, "inspect", "--format", "{{.State.ExitCode}} {{.State.OOMKilled}}",
                            container, timeout=5)
            if state not in (code + " true", code + " false"):
                raise ValueError("inconsistent Docker exit evidence")
            report.update(oom_killed=state.endswith(" true"), stage="exited")
            report["status"] = "ok" if state == "0 false" else "failed"
        except subprocess.TimeoutExpired:
            report.update(timed_out=True, status="timeout", error=report["stage"] + " timed out")
        except (OSError, subprocess.CalledProcessError, ValueError) as exc:
            report.update(status="error", error=type(exc).__name__)
        finally:
            # A killed wait client leaves its case running. Explicit removal
            # targets only this case and also stops a timed-out process tree.
            try:
                _remove(log, name, container)
                report["cleanup_ok"] = True
            except (OSError, subprocess.SubprocessError, ValueError) as exc:
                report["cleanup_error"] = type(exc).__name__
                if report["status"] == "ok":
                    report["status"] = "error"
            _save(directory, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    result = run_container(args.output, args.case)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
