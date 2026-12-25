# Groundhog reproduction record

Checked 25 December 2026. This record distinguishes source inspection, build success, functional execution, and a measured workload comparison. No Groundhog performance result has been obtained locally.

## Source and scope

- [Groundhog project](https://groundhog.mpi-sws.org/): sequential FaaS request isolation using a clean process snapshot. Its scope assumes one invocation at a time and no legitimate retained state between invocations.
- [Upstream source](https://gitlab.mpi-sws.org/groundhog/groundhog), pinned commit `7dcd203c3e4701b0530e548925852e229263a2a8`. LICENSE is **MIT**, Copyright (c) 2022 IPI.
- [Artifact instructions](https://gitlab.mpi-sws.org/groundhog/instructions), commit `e89b448d7c8a94d27626fa9f28e52bc85242ae71`. They recommend Ubuntu 20.04 and describe Python/C fork-based isolation as an additional baseline.
- [Python fork runtime](https://gitlab.mpi-sws.org/groundhog/openwhisk-runtime-python/-/tree/forkline), branch commit `22aef119bd38aaa553b857f2bcc0ba6bffdfc1cc`. The OpenWhisk runtime license is Apache-2.0. This was inspected, not run or copied into the prototype.

Third-party checkouts remain under `work/groundhog-repro/`, outside the prototype Git history. Owned CI adapters fetch the pinned upstream source into a disposable runner directory and preserve its license in evidence.

## Local execution evidence

Local host: Apple silicon macOS; Docker Linux `aarch64`, kernel `6.12.76-linuxkit`.

| Attempt | Observed outcome |
|---|---|
| Native arm64, unmodified upstream `make gh`, GCC 14.2.0 | Failed, exit 2. Source uses x86 `rax/rip/orig_rax`, `PTRACE_GETREGS`, `PTRACE_GETFPREGS`, and `rdtscp`. See `../evidence/groundhog-local/native-build.json` and `native-build.log`. |
| amd64 container under local emulation, unmodified `make gh` | Succeeded, exit 0. See `amd64-build.log` and `amd64-build-exit.txt`. |
| Actual upstream `hello-world`, five invocations requested | Aborted, exit 134, at `src/proc_cr.c:66` asserting successful `PTRACE_GETFPREGS`. No completed snapshot/restore measurement. See `amd64-runtime.log` and `amd64-runtime-exit.txt`. |
| Own-child syscall compatibility probes | `PTRACE_TRACEME` succeeded both natively and under emulation. Under emulation, `PTRACE_GETREGS` and `PTRACE_GETFPREGS` each returned -1 with errno 5 (`EIO`). A successful basic trace probe was insufficient. See `native-ptrace.json`, `emulated-ptrace.json`, `emulated-registers.json`. |

The native base image was `python@sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704`; the amd64 image was `python@sha256:e8a38829209aea82774882e5157e1f7c3e8c8393ff53a697b3580896e57f345c`. Build dependency images were created with Dockerfiles saved alongside the evidence. Containers had network disabled during source build/execution, all capabilities dropped, and no host security setting changed. Package installation happened while building disposable dependency images.

This establishes a local architecture/emulation blocker, not a defect in Groundhog on its supported native platform. Substituting model reset costs would not be a Groundhog benchmark.

## Native hosted-runner route

Prepared `.github/workflows/groundhog.yml`, `scripts/groundhog_ci.sh`, and `scripts/groundhog_official_tests.py` in the prototype. The manually triggered workflow uses an ephemeral native x86_64 Ubuntu 22.04 runner and Python 3.12. It builds pinned unmodified Groundhog, runs the official functional cases with proper failure detection, and calls the prototype's shared workload benchmark. Its artifact records source hashes, compiler/runtime/kernel, all test status, restore counts, logs, and workload output.

The upstream `make all` sets `cap_sys_ptrace,cap_sys_admin+ep` on the manager. These are needed for tracing and access to physical-frame-number fields from `/proc/pid/pagemap`; treating zeroed PFNs as valid would undermine restoration. Our runner follows this per-binary setup only on an ephemeral GitHub-hosted machine, removes capabilities on exit, and makes no global sysctl or kernel changes. The script refuses local/non-hosted execution of this setup. This is experimental baseline infrastructure, not a production deployment recommendation.

The original `test.sh` always exits zero, including when its text report says FAILED. Our harness checks process exit, error output, and exactly four restore samples for five invocations. For hello-world it also checks that the sequence resets to zero five times. Logs are drained completely and retained with bounded head/tail, total byte count, and digest. A failed prerequisite must stay visible; it must not be renamed a simulated success.

Native CI and two bounded diagnostics were subsequently executed. The first native run passed 12/13 upstream checks and then encountered a worker crash during the application benchmark. Repeated Python 3.12 traces and a same-host FFI diagnostic reproduced first-reset failures; Python 3.10 and PyDLL variants failed during calibration. See [the complete measured outcome](../PRESERVATION_RESULTS.md) and its linked raw artifacts. The integration remains unstable on the tested configurations; neither original-environment compatibility nor a comparative speedup has been established. All local and native failures are retained.

## Fair comparison requirements

Groundhog provides request-state isolation. Mid-computation grant validation, durable result retention, and recovery scheduling are separate concerns. Every arm should receive the same current-authority release gate, immutable task inputs, result-cache opportunities, quotas, and event visibility. In particular, do not make a reset baseline unnecessarily discard already completed, still-authorized results and then credit selective caching as a novel advantage.

A practical strong Python comparator is a pristine-parent fork baseline. The parent must never consume private inputs; each child reads its own request after fork. The upstream forkline launcher performs its first invocation in the parent, so that invocation must be public-only warm-up. That inspected launcher shows `os.fork`, `stdin.readline`, and `os.waitpid`, but does not by itself establish protection against a malicious child altering its parent, faking reset completion, or leaving descendants. An honest-workload fork timing experiment is useful, but is not an arbitrary-compromise containment proof. A trusted gate must also be outside untrusted worker memory.

Groundhog's `keepalive=N` runs N invocations and N-1 restores; its manager kills the child on the final restore. It asserts this count before exit. Its stats writer embeds the runtime argument in a filename, so invoke `python3` through PATH rather than passing an absolute interpreter filename. Send input only after the post-checkpoint/post-restore ready event to avoid buffered input replay.
