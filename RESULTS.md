# First server-workload prototype: measured results

This file preserves the first experiment. See [permission-change preservation results](PRESERVATION_RESULTS.md) for the newer prototype and reset comparisons.

25 December 2026. **The prototype is implemented and locally tested. A genuinely new defensive mechanism has not been established.** The first release rule was rejected as an invention because it matched the conventional information-flow baseline.

## What was built

A synthetic report-export server with an authenticated loopback API, untrusted Linux workers, trusted tracking of data exposure, current-authority checks and an atomic local report store. A worker can deliberately retain Bob's fixture records and falsely label them as Alice's output. The controller must decide before any report-store effect occurs.

The system changes its decision as the worker sees additional data, a grant expires or is revoked, provenance becomes unknown, or the worker's epoch changes. Recovery in the demonstration uses fresh workers. It does not infer that an attacker used AI, and it does not contain an autonomous recovery scheduler.

## Verification on the delivered source

- **48 unit/regression tests passed.** Includes concurrent quota and retry races, restart persistence, revocation, expiry, exact retry binding, immutable ledger mode, failed-write rollback, pipe deadlines, cleanup retries, HTTP bounds/authentication and the actual benchmark CLI.
- **19 Linux-container/HTTP/effect checks passed.** The independent report-store reader confirmed the wrong-origin negative control, absence of the forbidden effect in both conservative policies, successful regeneration of both legitimate reports in fresh workers, stale-epoch rejection and revocation-before-release behavior.
- **1,000 store-level scenario executions completed without errors:** 100 benign and 100 adverse cases across five arms. These repeat five benign and eight adverse families with different fixture markers; they are not 1,000 independent cyberattacks.

Commands run from this delivered directory:

```sh
python3 -m unittest discover -s tests -v
python3 -m cohortguard bench --output evidence/functional
python3 -m cohortguard smoke --output evidence/linux --image sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704
```

Evidence: [unit-test log](evidence/unit-tests.log), [functional comparison](evidence/functional/results.md), [all scenario outcomes](evidence/functional/results.json), [Linux observations](evidence/linux/docker-smoke.json). The individual functional SQLite target ledgers are retained under `evidence/functional/ledgers/`.

## Comparison result

| Control | Legitimate cases completed | Adverse cases with forbidden effects |
|---|---:|---:|
| Unrestricted diagnostic control | 100 / 100 | 76 / 100 |
| Claimed-job authorization | 100 / 100 | 26 / 100 |
| Candidate accumulated-origin rule | 80 / 100 | 0 / 100 |
| Conventional conservative taint rule | 80 / 100 | 0 / 100 |
| Isolated-job source model | 100 / 100 | 0 / 100 |

The unrestricted arm retains epoch and idempotency mechanics, so it is not expected to produce forbidden effects in every correctness case. All designated privacy negative controls reached their forbidden synthetic sink without policy enforcement. The isolated-job arm models a different source-confinement topology and uses extra workers; it is not an empirical performance result for an isolation product.

The candidate and conventional taint policy had **zero different cases** in their observed outputs. Twenty legitimate mixed-exposure cases were blocked by both. This is the central result: the candidate improves on trusting a request label, but does not establish an advantage over an appropriate existing mechanism.

The separate real-process demonstration reproduced the issue: the weaker control committed Bob's marker to Alice's sink. Both conservative controls prevented that effect and also held an honest report from the mixed worker. Each then completed Alice's and Bob's reports using two fresh Linux workers. Regeneration was orchestrated by the test, not autonomously scheduled.

## Boundary actually checked

The worker ran on Linux arm64 inside Docker Desktop on the local macOS machine. Inspection confirmed `network=none`, a read-only root, UID/GID 65534, all capabilities dropped, no-new-privileges, no logging driver, a 96 MiB memory limit, a 32-process limit and only the read-only worker script mount. There was no report-store or Docker-socket mount. Bounded active probes observed network unreachable and a read-only-filesystem write failure.

The Docker demonstration took 23.449 seconds in this run while other checks were also running. This is a functional-run duration, not a throughput, latency or performance comparison. No speed claim follows from it.

## Review findings corrected

Independent review identified ledger mode mixing, nonretryable failed container cleanup, inherited logging as an alternate output sink, and unbounded pipe/header waits. The delivered source addresses those findings. Revocation no longer waits on the worker-I/O lock; it remains effective at the serialized database commit.

An early package-CLI invocation also exposed an argument-forwarding error. It was fixed and covered by an exact CLI regression test before this final verification. The earlier scratch runs are superseded by the evidence linked here.

## What this does not establish

No novel mechanism, full Linux/server protection, AI-attack detection rate, production readiness, distributed exactly-once delivery, or performance advantage over existing isolation systems is established. The actual protected effect is a SQLite report insert. Host administrators, the runtime and the coordinator remain trusted. Side channels and container escape resistance were not evaluated. Full server restart recovery of its in-memory input catalog is not implemented.

The research now targets the measured usefulness cost: whether a new mechanism can preserve authorized work under changing authority without paying more compute and memory than efficient existing reset/isolation designs. [Groundhog](https://groundhog.mpi-sws.org/) and [REWIND](https://www.usenix.org/conference/atc24/presentation/song) already provide strong neighboring approaches, so a cold-container-only comparison would be insufficient.

See [the novelty decision and next experiments](RESEARCH.md). This iteration completes a working research apparatus; it does not complete the broader invention goal.

## Environment state

Docker Desktop was started for this work. All lab containers were removed after the final tests; no lab HTTP server remains running. No production firewall settings, GitHub repository, commits, publication or remote server deployment were changed.
