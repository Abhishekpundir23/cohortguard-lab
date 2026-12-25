#!/usr/bin/env bash
# Run only on an ephemeral GitHub-hosted native Linux x86_64 runner.
# Upstream remains a separate pinned checkout, outside this repository's history.
set -euo pipefail
ulimit -c 0

if [[ "${GITHUB_ACTIONS:-}" != true || "${COHORTGUARD_HOSTED_RUNNER:-}" != github-hosted ]]; then
  printf '%s\n' 'Refusing capability setup outside an ephemeral GitHub-hosted runner.' >&2
  exit 2
fi
if [[ "$(uname -s)" != Linux || "$(uname -m)" != x86_64 ]]; then
  printf '%s\n' 'Groundhog upstream requires native Linux x86_64 for this experiment.' >&2
  exit 2
fi

project_root="$(cd "$(dirname "$0")/.." && pwd)"
evidence_dir="${1:?Pass an evidence directory}"
mkdir -p "$evidence_dir"
evidence_dir="$(cd "$evidence_dir" && pwd)"
exec > >(tee "$evidence_dir/ci.log") 2>&1
upstream_dir="$(mktemp -d "${RUNNER_TEMP:?}/groundhog-upstream.XXXXXX")"
upstream_sha=7dcd203c3e4701b0530e548925852e229263a2a8
cleanup() {
  exit_code=$?
  if [[ -f "$upstream_dir/build/groundhog-launcher" ]]; then
    sudo setcap -r "$upstream_dir/build/groundhog-launcher" || true
  fi
  printf '{"exit_code":%s}\n' "$exit_code" > "$evidence_dir/ci-exit.json"
}
trap cleanup EXIT

git -C "$upstream_dir" init --quiet
git -C "$upstream_dir" remote add origin https://gitlab.mpi-sws.org/groundhog/groundhog.git
git -C "$upstream_dir" fetch --quiet --depth 1 origin "$upstream_sha"
git -C "$upstream_dir" checkout --quiet --detach FETCH_HEAD
test "$(git -C "$upstream_dir" rev-parse HEAD)" = "$upstream_sha"
cp "$upstream_dir/LICENSE" "$evidence_dir/upstream-LICENSE.txt"
printf '%s\n' "$upstream_sha" > "$evidence_dir/upstream-commit.txt"
python3 - "$evidence_dir/environment.json" <<'PY'
import json, os, pathlib, platform, subprocess, sys
metadata = {
    "platform": platform.platform(), "machine": platform.machine(),
    "python": sys.version, "python_executable": sys.executable,
    "cpu_count": os.cpu_count(),
    "cpu_affinity": sorted(os.sched_getaffinity(0)),
    "kernel": platform.release(),
    "gcc": subprocess.check_output(["gcc", "--version"], text=True).splitlines()[0],
    "prototype_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
    "github_run_id": os.environ.get("GITHUB_RUN_ID"),
    "github_run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
    "scope": "Synthetic local workload on native hosted Linux; not a production containment evaluation",
}
pathlib.Path(sys.argv[1]).write_text(json.dumps(metadata, indent=2) + "\n")
PY
lscpu --json > "$evidence_dir/lscpu.json"
capsh --print > "$evidence_dir/runner-capabilities.txt"

(
  cd "$upstream_dir"
  make gh
  make -C tests
) > "$evidence_dir/build.log" 2>&1

# These are the capabilities prescribed by upstream's Makefile for its manager.
# They expose pagemap PFNs and ptrace only to this disposable test binary.
# No sysctl, kernel, host firewall, or global privilege policy is changed.
sudo setcap cap_sys_ptrace,cap_sys_admin+ep "$upstream_dir/build/groundhog-launcher"
getcap "$upstream_dir/build/groundhog-launcher" | tee "$evidence_dir/manager-capabilities.txt"

if [[ "${COHORTGUARD_FFI_DIAGNOSTIC:-false}" == true ]]; then
  printf '%s\n' 'FFI DIAGNOSTIC ONLY: one runner/build; full official suite not run; CDLL and PyDLL attempts both retained.'
  cd "$project_root"
  benchmark_cpu="$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')"
  overall_status=0
  for loader in CDLL PyDLL; do
    set +e
    COHORTGUARD_SHIM_LOADER="$loader" taskset --cpu-list "$benchmark_cpu" \
      python3 -m cohortguard.recovery_bench \
      --output "$evidence_dir/workload-$loader" \
      --groundhog-launcher "$upstream_dir/build/groundhog-launcher" \
      --groundhog-library "$upstream_dir/build/groundhog-tracee-lib.so" \
      --engines groundhog --trials 50 \
      --case-filter skewed-mid_before_capture-reset_each
    workload_status=$?
    set -e
    printf '{"diagnostic_only":true,"loader":"%s","official_exit_code":null,"official_suite":"not_run","workload_exit_code":%s}\n' \
      "$loader" "$workload_status" > "$evidence_dir/stages-$loader.json"
    if [[ "$workload_status" -ne 0 ]]; then
      overall_status=1
    fi
  done
  exit "$overall_status"
fi

if [[ "${COHORTGUARD_DIAGNOSTIC:-false}" == true ]]; then
  printf '%s\n' 'DIAGNOSTIC ONLY: the full official suite is not run and no suite pass is claimed.'
  cd "$project_root"
  benchmark_cpu="$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')"
  set +e
  taskset --cpu-list "$benchmark_cpu" python3 -m cohortguard.recovery_bench \
    --output "$evidence_dir/workload" \
    --groundhog-launcher "$upstream_dir/build/groundhog-launcher" \
    --groundhog-library "$upstream_dir/build/groundhog-tracee-lib.so" \
    --engines groundhog --trials 50 \
    --case-filter skewed-mid_before_capture-reset_each
  workload_status=$?
  set -e
  printf '{"diagnostic_only":true,"official_exit_code":null,"official_suite":"not_run","workload_exit_code":%s}\n' \
    "$workload_status" > "$evidence_dir/stages.json"
  exit "$workload_status"
fi

set +e
python3 "$project_root/scripts/groundhog_official_tests.py" \
  --upstream "$upstream_dir" --output "$evidence_dir/official"
official_status=$?
cd "$project_root"
benchmark_cpu="$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')"
taskset --cpu-list "$benchmark_cpu" python3 -m cohortguard.recovery_bench \
  --output "$evidence_dir/workload" \
  --groundhog-launcher "$upstream_dir/build/groundhog-launcher" \
  --groundhog-library "$upstream_dir/build/groundhog-tracee-lib.so"
workload_status=$?
set -e
printf '{"official_exit_code":%s,"workload_exit_code":%s}\n' \
  "$official_status" "$workload_status" > "$evidence_dir/stages.json"
test "$official_status" -eq 0
test "$workload_status" -eq 0
