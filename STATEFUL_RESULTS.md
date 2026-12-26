# Source-dependent state screening

Follow-up: the [completed held-out comparison](HELDOUT_RESULTS.md) tests the frozen threshold on three different queues and six event traces. The screening measurements below remain unchanged.

The larger-state fixture completed all 60 screened cases: all 300 still-authorized reports reached the SQLite effects store, with zero forbidden effects. The Linux product suite passed 105 tests. These results validate the tested adapter behavior and expose a conditional reset-cost tradeoff; they do not establish a general performance win, a new security primitive, or novelty.

The experiment was [preregistered at commit `0e38699`](https://github.com/Abhishekpundir23/cohortguard-lab/commit/0e38699) in the [screening plan](research/stateful-screening-plan.md). The queue was `A B C A B C`, with work/pass values `(1, 8, 1, 1, 8, 1)`. Each profile/engine/policy ran once with no permission change and once with A revoked after the final initial capture. Plans were frozen using calibration before the event was supplied. All arms used the same fixture, cache behavior, escrow, current-authority release gate, and repair rules.

## Evidence and environment

The [complete results](evidence/stateful-screening/results.json) contain calibration samples, selected cuts, traces, timing, payload sizes, RSS and correctness counters. The [case journal](evidence/stateful-screening/cases.jsonl) retains starts and outcomes; [raw evidence](evidence/stateful-screening/raw-evidence.zip) retains detailed run files. See the [Linux test log](evidence/stateful-screening/linux-tests.log) and [environment record](evidence/stateful-screening/environment.json) for reproduction details.

The run used Linux aarch64 in Docker, Python 3.12.15, a one-CPU quota and a 256 MiB limit for the **entire container**. A CPU quota is not affinity pinning: the reported affinity mask exposed ten logical CPUs. The fresh-process engine uses process replacement; the warm-fork engine uses the existing honest-fixture reset path. Comparisons below are within each profile and engine, not pooled cross-engine claims.

Each source materializes and retains immutable source-dependent bytes. Positive profiles contain exactly the requested KiB per source; the requested zero profile is an explicit 64-byte control. Reports scan every payload byte for aggregates on each pass. Cold materialization and warm report costs are calibrated separately, and the planner charges materialization once per distinct source per epoch. The result oracle runs before the timed case.

## Observed completion times

Values are mean post-start completion time in milliseconds, including measured planning time. Each cell is the arithmetic mean of **two fixed event cases with one observation each**. This is not a sampled event distribution, confidence interval, throughput result, or tail-latency estimate. Full startup-inclusive times remain in the raw results.

| Payload per source | Engine | Minimax candidate | Reactive only | Fixed pairs | Reset each | Source boundary |
|---|---|---:|---:|---:|---:|---:|
| 64-byte control | Fresh process | 122.72 | 123.94 | 242.42 | 483.90 | 489.77 |
| 64-byte control | Warm fork | 83.94 | 81.19 | 96.11 | 110.97 | 110.54 |
| 256 KiB | Fresh process | 244.40 | 248.54 | 340.42 | 567.74 | 564.70 |
| 256 KiB | Warm fork | 192.32 | 204.71 | 189.90 | 194.62 | 193.60 |
| 2048 KiB | Fresh process | 889.96 | 1050.24 | 1015.44 | 1145.71 | 1128.06 |
| 2048 KiB | Warm fork | 767.22 | 1031.79 | 881.87 | 770.77 | 766.80 |

The candidate chose exactly the same cuts as an existing baseline in **five of six** profile/engine groups:

- Both 64-byte controls and fresh-process 256 KiB: no proactive cuts, identical to reactive-only recovery.
- Warm-fork 256 KiB and 2048 KiB: cuts `[1, 2, 3, 4, 5]`, identical to reset-each and source-boundary on this alternating queue.

Small timing differences between identical-cut policies can reflect run variation and planning overhead. They do not establish an advantage from a different mechanism. In particular, the warm-fork 2048 KiB result is a selection of the fast reset-each baseline.

Fresh-process 2048 KiB was the only group with a distinct candidate partition: cuts `[1, 4]`, before the second and fifth tasks. Its two events show the tradeoff hidden by the mean:

| Fresh-process 2048 KiB event | Candidate ms | Reactive ms | Candidate preserved/repaired | Reactive preserved/repaired |
|---|---:|---:|---:|---:|
| No change | 899.64 | 710.22 | 6 / 0 | 6 / 0 |
| Late A revocation | 880.28 | 1390.26 | 4 / 0 | 0 / 4 |

The candidate paid about 189 ms extra when permissions stayed unchanged, but avoided four repairs in the selected late-A event. This event is favorable to its partition: modeled collateral repair debt was zero for A, about 172 ms for B and 107 ms for C. Other revoked sources and event positions remain necessary before claiming robust benefit.

## A simpler explanation remains viable

A [post-hoc check](evidence/stateful-screening/threshold-check.json) found that this rule reproduces the candidate cuts in **all six** groups: before each task after the first, reset when that task's calibrated warm end-to-end cost exceeds the calibrated reset cost. The threshold produces empty cuts for both controls and fresh-process 256 KiB, `[1, 4]` for fresh-process 2048 KiB, and all five cuts for both larger warm-fork profiles.

This was discovered after screening. It is not a measured additional baseline and does not prove general equivalence. It does show that this experiment cannot attribute its observations to full minimax optimization rather than a simple calibrated threshold. The threshold must be frozen and measured on held-out cases before the candidate's extra complexity can be justified.

## Scope and limits

The largest retained payload was 6 MiB across three sources. That is larger, source-dependent state, but it does not establish memory pressure against the 256 MiB container limit. Logical retained bytes exclude Python objects, allocator overhead, report temporaries and interpreter memory. Histogram computation uses an additional temporary of one payload's size.

Worker RSS is a process high-water metric, not whole-container memory or current retained payload. Fresh-process RSS was identical across policies within each profile: 27412 KiB for the first two profiles and 31508 KiB for 2048 KiB. Pre-exec or inherited process history may affect this high-water measurement; this run did not isolate that cause. The readings do not demonstrate physical erasure or service-wide memory savings. On Linux, resource usage is preserved across `execve`, and child high-water reporting does not represent a simultaneous process-tree peak. [Linux getrusage documentation](https://man7.org/linux/man-pages/man2/getrusage.2.html)

The worker receives a trusted public recipe for generating synthetic source data. The benchmark checks honest computation, recorded exposure, preservation, repair and SQLite effects. It does not test secure transport of real sensitive inputs, arbitrary-compromise containment, or hostile-worker memory isolation. The fork path remains an honest performance fixture. Reported compute CPU includes materialization CPU; the separate materialization field is a subset, not an extra quantity to add. Calibrated warm task time also includes IPC and serialization.

Groundhog was excluded because its real integration remains unresolved. The earlier reset and calibration failures remain documented in the [reproduction record](research/groundhog-reproduction.md) and [compatibility record](research/groundhog-compatibility.md). No fork cost or modeled cost substitutes for a Groundhog result, and this screening neither resolves those failures nor establishes an upstream security defect.

## Next work

Preregister the calibrated threshold baseline, held-out source order and cost skew, event identities/positions, repetition count and reporting rules before the next measurements. Include unchanged work, other late revocations, a mid-queue permission change between computation and capture, and two changes. The current before-capture hook executes after computation returns; it is a capture-time permission race, not an interruption during a scan.

Compare candidate and threshold partitions as well as paired completion times, retained/repaired authorized work, reset/materialization counts and failures. Preserve unchanged-work penalties and identical-policy outcomes. Any later optimizer adjustment needs a fresh held-out comparison. No novelty or general winner is claimed from this screening.
