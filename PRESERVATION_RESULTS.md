# Preservation experiment: measured results

25 December 2026. The prototype preserves authorized captured reports and regenerates authorized work after permission changes. Its reset planner remains an experimental candidate: neither unique invention nor a consistent performance advantage is established.

Follow-up, 26 December: [larger-state screening results](STATEFUL_RESULTS.md) add source-dependent reports, 105 passing Linux tests and 60 completed cases. The original measurements below remain the evidence for this earlier experiment.

## Local functional evidence

- **All 88 tests passed on native Linux** in [prototype CI](https://github.com/Abhishekpundir23/cohortguard-lab/actions/runs/51831343405). The independent planner oracle covers 2,916 queue/cost/budget combinations within that suite. On macOS, 84 tests passed and four Linux-only process tests were skipped. Those four also passed locally in Docker under Python optimization. Prototype CI is separate from experimental Groundhog compatibility.
- [18 Docker preservation checks passed](evidence/preservation-linux/preservation-smoke.json). An A report captured before B was delivered survived B's revocation and worker destruction. A later honest A report and a deliberately wrong-source proposal were held. A distinct clean container regenerated authorized A work. Unknown provenance and stale epochs were rejected.
- [200 local Linux process scenarios completed](evidence/recovery-local/results.json): four queues, five event profiles, five policies, two reset implementations, one repeat. All 560 still-authorized reports committed; no forbidden report-store effects were observed. These are repeated synthetic fixtures, not 200 independent cyberattacks.

The functional Docker test is separate from the honest-compute process measurements. The latter do not establish containment of arbitrary native-code compromise in a fork child.

## Local comparison

Every arm uses the same grants, artifact capture, atomic commit gate and shared clean-repair rule. Each row covers 20 scenarios and 56 authorized reports. Lower time is better; preserved reports avoid replay, while regenerated reports still count as successful legitimate work.

| Reset implementation | Policy | Preserved / authorized | Repaired | Initial + recovery resets | Mean post-start completion, ms |
|---|---|---:|---:|---:|---:|
| Fresh process | Reset each | 56 / 56 | 0 | 83 | 269.20 |
| Fresh process | Source boundary | 56 / 56 | 0 | 48 | 185.52 |
| Fresh process | Fixed pairs | 47 / 56 | 9 | 38 | 198.18 |
| Fresh process | Reactive only | 38 / 56 | 18 | 12 | 101.41 |
| Fresh process | Candidate minimax | 41 / 56 | 15 | 14 | 103.18 |
| Warm fork | Reset each | 56 / 56 | 0 | 83 | 90.34 |
| Warm fork | Source boundary | 56 / 56 | 0 | 48 | 72.64 |
| Warm fork | Fixed pairs | 47 / 56 | 9 | 38 | 74.41 |
| Warm fork | Reactive only | 38 / 56 | 18 | 12 | 63.56 |
| Warm fork | Candidate minimax | 52 / 56 | 4 | 38 | 70.38 |

The candidate avoided some recomputation, but reactive recovery had lower average post-start time in this run. The result does not support a claim that the candidate is generally faster. Planning optimizes a worst-case single-revocation cost model, not average wall time across this mixture of events. Calibration, store bookkeeping, and a small number of samples also limit interpretation.

Local platform: Docker Linux aarch64 on Apple silicon; Python 3.12.15; one CPU quota and 256 MiB container limit for the entire benchmark. Median measured reset costs were 34.192 ms for process restart and 0.333 ms for fork. These are not native Groundhog measurements. Post-start completion includes planning, input/exposure bookkeeping, computation, capture, recovery and commits; it excludes initial database/grant setup and first-process startup. Full timings and source hashes are in JSON.

## Groundhog reproduction

Unmodified upstream does not build natively on this arm64 environment. Under local amd64 emulation it builds but aborts at the required floating-point-register snapshot operation. The [reproduction record](research/groundhog-reproduction.md) and [raw local evidence](evidence/groundhog-local/) retain those failures.

The first [native x86 run](https://github.com/Abhishekpundir23/cohortguard-lab/actions/runs/51829771031) used upstream commit `7dcd203c3e4701b0530e548925852e229263a2a8`, Ubuntu 22.04, kernel 6.8 and Python 3.12. It passed **12 of 13 upstream checks**; the multithreaded malloc case timed out after 90 seconds. The shared workload completed 200 fresh-process cases, 200 fork cases and 74 Groundhog cases before the next Groundhog case crashed. Its ledger locates the crash at the first reset, before the second task and before any permission change. The upstream manager's restoration-count assertion followed the worker failure. This incomplete attempt produced no final timing summary. [Preserved observations and raw evidence](evidence/groundhog-native-attempt1/)

The [interpreter diagnostic](https://github.com/Abhishekpundir23/cohortguard-lab/actions/runs/51830680064) retained **47/50 completed Python 3.12 traces and three failures**, each on the first reset before revocation. Stack traces point to the restored checkpoint FFI call. The Python 3.10 job failed during XSTATE register restoration in calibration, before any workload trace. The jobs used separate hosted machines, so that difference cannot be attributed solely to interpreter versions. [Diagnostic records](evidence/groundhog-interpreter-diagnostic/)

The paper and artifact used older environments, including Linux 5.4 and a Python 3.8.2 runtime. No matching public compatibility patch was found in the targeted search. These failures establish an unsupported integration on the tested configurations, not a demonstrated security defect in Groundhog or an advantage for this candidate. [Compatibility research](research/groundhog-compatibility.md)

The [final same-machine FFI diagnostic](https://github.com/Abhishekpundir23/cohortguard-lab/actions/runs/51831224471) kept Python 3.12, the upstream build and the AMD EPYC 7763 runner fixed. **CDLL completed 47/50 traces, with three first-reset SIGSEGVs. PyDLL failed during calibration because restoration returned to the current call rather than the checkpoint; no PyDLL workload traces ran.** Keeping the GIL across the native call did not fix this integration. The bounded diagnostic sequence stopped. [Final records and raw evidence](evidence/groundhog-ffi-diagnostic/)

Actual upstream Groundhog was exercised; it was not replaced by a model. The incomplete/unstable runs do not support a comparative performance claim, and successful-case timings are not an unconditional baseline. The independent multithreaded upstream timeout also remains unresolved. No unavailable, emulated or modeled reset is counted as a successful Groundhog measurement.

Source provenance: all Python-module hashes in the completed local 200-case run match commit `6209f20359e08ecbf2a5b99d5bd44bcda5608b82`. The native attempts record their own commit/environment/source hashes. Later changes preserve per-case failures, add crash diagnostics and expose the FFI test option; earlier failures remain published.

## What this establishes

The preservation protocol works for the explicit input, output and permission routes tested. The exact planner matches its finite objective, and all comparator policies receive the same preservation opportunity. That is useful experimental infrastructure, not proof of a new class of firewall.

The next research gate is a reproducible improvement over strong warm-reset and reactive baselines on representative workloads with larger memory state, bounded total resources, real deadlines and independently selected traces. Any claim must include planning/metadata overhead and unfavorable cases. REWIND, FaasCamp and tenant-affinity pools remain prior-art comparisons, not implementations measured here.
