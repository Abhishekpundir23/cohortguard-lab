# Groundhog compatibility check

Checked 25 December 2026. This is a targeted compatibility search, not a diagnosis of the observed SIGSEGV. No source changes were made.

## Verified upstream evidence

- The public [repository API](https://gitlab.mpi-sws.org/api/v4/projects/groundhog%2Fgroundhog/repository/commits?per_page=20) returns two commits: the August 2022 public release and `7dcd203c3e4701b0530e548925852e229263a2a8` from 9 September 2022, which defaults to `PTRACE_SEIZE`. The public branch list contains only `main`, and the tag list is empty. I found no later public compatibility patch. A newer repository activity timestamp is not evidence of a code update.
- The [public issue API](https://gitlab.mpi-sws.org/api/v4/projects/groundhog%2Fgroundhog/issues?scope=all&state=all&per_page=100) and [merge-request API](https://gitlab.mpi-sws.org/api/v4/projects/groundhog%2Fgroundhog/merge_requests?scope=all&state=all&per_page=100) returned empty lists. This means no publicly visible reports were returned; it does not establish that no one has reported a problem privately. Browser-style web retrieval of the issue pages failed, so the API was checked directly.
- The [pinned README](https://gitlab.mpi-sws.org/groundhog/groundhog/-/blob/7dcd203c3e4701b0530e548925852e229263a2a8/README.md) recommends Ubuntu 20.04 and describes a Linux 3.11+ feature requirement. It explicitly documents a soft-dirty tracking bug affecting Linux 5.6–5.11, fixed in 5.12, with a linked kernel discussion and detector. A minimum feature version is not an exhaustive compatibility promise for later kernels. The documented old bug alone does not explain a crash on Linux 6.8.
- The [artifact's Groundhog Python runtime Dockerfile](https://gitlab.mpi-sws.org/groundhog/openwhisk-runtime-python/-/blob/groundhog/core/python3ActionLoop/Dockerfile) currently pins `python:3.8.2-buster`; the forkline branch uses the same Python base. This was verified through the public raw-file API. I found no explicit upstream Python 3.10/3.12 compatibility statement or validation matrix.
- The [paper](https://people.mpi-sws.org/~dg/papers/eurosys2023-groundhog.pdf), sections 4.5, 5 and appendix A, evaluates native x86 hardware with Ubuntu 20.04 and stock Linux 5.4. It assumes accessible ptrace, procfs and soft-dirty tracking; functions use platform services for persistent state and do not directly open files/network connections. These assumptions are separate from modern interpreter compatibility.
- The upstream [Python test](https://gitlab.mpi-sws.org/groundhog/groundhog/-/blob/7dcd203c3e4701b0530e548925852e229263a2a8/tests/simple-operations.py) and runtime launcher invoke the library through `ctypes.CDLL`. Our adapter's use of that interface is therefore consistent with an upstream example; it is not by itself evidence of either correct integration or the crash's cause.

## What our evidence currently supports

The existing local reproduction record reports native Ubuntu 22.04 userspace, Linux `6.8.0-1077-azure`, and Python 3.12.16. Twelve of thirteen official checks passed; the multithreaded malloc check timed out. A separate application worker later received SIGSEGV on its first reset, before its permission event. These observations establish failures in this particular environment/integration. They do not identify a Python, kernel, Groundhog, or adapter defect.

The matching Python 3.10/3.12 diagnostic matrix belongs to the other investigation and should be reported from its actual artifacts. A small matrix passing after an earlier failure would bound reproducibility, not erase the earlier failure or prove full reliability.

## Remaining hypotheses and discriminating checks

1. **Environment compatibility:** the tested interpreter, libc and kernel differ from the artifact's environment. Compare the same adapter/input against the published Python 3.8.2 userspace and, separately, the paper's kernel baseline if available. A container changes userspace, not its host kernel.
2. **Snapshot/restore or adapter state:** preserve the first failing worker's signal, stack trace/core where available, exact input trace, memory-map and manager log evidence. Do not infer the failing subsystem from a later manager restoration-count assertion.
3. **Independent threading issue:** the malloc timeout and single-threaded Python crash need separate reproducers until evidence links them. The malloc test has buffered stdout, so empty output does not locate its hang.
4. **Soft-dirty behavior:** running the upstream detector on the exact failing kernel is a bounded functional check. A passing detector covers its scenario only; a failing check would provide concrete evidence. Avoid asserting that a documented 5.x bug has returned merely because restore failed.

No primary public issue or published patch specifically matching Python >=3.10 plus Linux 6.x was found in this targeted search. Preserve the failed run and qualify the Groundhog comparison as incomplete until a full comparable run succeeds with an explicitly recorded configuration.
