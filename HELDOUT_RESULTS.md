# Held-out reset threshold results

The [follow-up experiment](TEMPORAL_RESULTS.md) now checks release authority in transaction order. The measurements below used the original batch protocol.

26 December 2026. **All 648 cases completed: 2592/2592 authorized reports committed, 1296 revoked-source tasks canceled, and zero forbidden report-store effects.** The independent audit passed on every ledger, 4005 captured artifacts, 1296 journal records and all 540 paired timing ratios. Source hashes remained unchanged and match the committed implementation. The run took 1138.22 seconds including calibration, untimed oracle work and evidence recording.

The main research result is negative for the optimizer's distinctive value: **every candidate plan matched at least one simple baseline**. The holdout does not establish a new scheduling mechanism or a general performance advantage. All policies eventually completed the same authorized work; differences were in preservation, recomputation and time, not final legitimate completion count.

## What the held-out cases changed

The candidate and threshold matched in four of the six engine/queue groups. They differed on the two clustered-source groups, where the candidate exactly matched both source-boundary and fixed-pair policies:

| Engine | Queue | Candidate cuts | Threshold cuts | Existing identical candidate policy |
|---|---|---|---|---|
| Fresh process | Clustered | `[2, 4]` | `[1, 3, 5]` | Source boundary; fixed pairs |
| Fresh process | Reordered | `[4]` | `[4]` | Threshold |
| Fresh process | Repeated | `[2, 5]` | `[2, 5]` | Threshold |
| Warm fork | Clustered | `[2, 4]` | `[1, 2, 3, 4, 5]` | Source boundary; fixed pairs |
| Warm fork | Reordered | `[1, 2, 3, 4, 5]` | Same | Threshold; reset each; source boundary |
| Warm fork | Repeated | `[1, 2, 3, 4, 5]` | Same | Threshold; reset each; source boundary |

Across the 216 candidate/baseline pairs with identical cuts, preservation, repairs, resets, materializations, executed work and logical traces also matched. Small timing differences between these pairs do not demonstrate a different mechanism. A post-hoc selector between simple policies could reproduce these six choices, but such a selector was not a preregistered or measured additional arm; this is not evidence of general equivalence.

On clustered sources, the candidate was faster than threshold in 18/18 fresh-process pairs and 17/18 warm-fork pairs. Per-event median paired candidate/threshold ratios were 0.804–0.927 for fresh processes and 0.948–0.984 for warm forks. One warm-fork late-A repeat reversed the comparison. More importantly, the candidate's clustered plan was already the source-boundary/fixed-pair plan. These observations do not justify the extra exact optimization.

The adverse result is also visible: **candidate completion was slower than reactive recovery in all 18 unchanged-permission paired observations**. Per-cell median candidate/reactive ratios ranged from 1.043 to 1.231. In the fresh-process repeated-source queue, it also lost all three repeats for late-C revocation, the mid-A event and two changes (median ratios 1.209, 1.214 and 1.165). Proactive separation can avoid replay in other events, but these costs cannot be hidden in a pooled average. [All per-event times, ratios, cuts and preservation counts](evidence/heldout-reset/tables.md) remain available for all six policies.

## Decision and next step

Retain the exact optimizer as a small reference and keep the null findings. This holdout provides no reason to keep tuning the same static six-task objective as an invention. The next milestone is an ordered authority-history extension and independent temporal audit for fresh experimental ledgers, following [the design gate](research/temporal-authority-audit.md). It must distinguish effects committed before revocation, denied later attempts, original-effect retries and later-disputed provenance before any streaming/deadline scheduler is added. That is a correctness prerequisite, not itself a novelty claim.

A future availability hypothesis must earn its value against simple policies and source-affinity pools under equal total resources, with offered-work deadlines, observed policy-update latency and adverse cases retained. Groundhog compatibility work remains bounded and unresolved; this result supplies no new reason to repeat its failed diagnostics.

## Reproduction and interpretation

The [frozen protocol](research/heldout-plan.md) was pushed in [19cb32c](https://github.com/Abhishekpundir23/cohortguard-lab/commit/19cb32c5ddb2e5d63bcb57e2b595190ac0ec83ae) before measurements. The measured Python source is [88d6269](https://github.com/Abhishekpundir23/cohortguard-lab/commit/88d62699944a7e35fbdef1d3fcf15e355b0f4bdb). It adds a frozen threshold baseline and a paired, failure-aware driver; it does not change the authority gate or exact candidate optimizer. [Source CI passed](https://github.com/Abhishekpundir23/cohortguard-lab/actions/runs/51980787968), and all 121 tests passed locally in Linux, including small capture-time and multiple-revocation integration cases.

Three manually specified holdout queues change clustering, cost association and source order. Six event traces cover unchanged grants, late revocation of each source, a permission change after computation but before capture, and two changes. Six policies run on fresh-process and warm-fork engines, three repeats each, at 2048 KiB per source. This yields 648 cases. These are controlled synthetic traces, not customer workloads or independent cyberattacks.

One public-data calibration per engine is shared by all policies and queues. Every plan is frozen before events. Policy treatments run adjacent within deterministically shuffled engine/queue/event/repeat blocks. The candidate knows the queue, but no policy receives the future event. All arms share source caches, grants, immutable escrow, the current-authority gate and clean repair. The optimizer remains a single-late-revocation cost model; the mid-execution and two-change traces deliberately test outside that model.

Post-start time includes input bookkeeping, compute, capture, reset/recovery, report commits and a charge for measured plan construction. It excludes initial database/grant setup and initial worker startup; the full metric includes these. Calibration and expected-report oracle work are outside individual case times; total driver time includes them without separately measuring oracle duration. The fixed plans are reused, but each case is charged their measured planning cost. All six policies include diagnostic scoring in that charge.

Each median in the tables covers three repeats of one fixed engine/queue/event/policy. Candidate/baseline ratios pair the same repeat and event, then take their median. These are descriptive comparisons, not confidence intervals, statistical superiority tests or a representative event distribution. Equal-cut policies cannot establish a different scheduling mechanism. All failures and missing pairs must remain visible; the driver is designed to fail completeness rather than turn a missing comparator into a win.

## Evidence and limits

[Results](evidence/heldout-reset/results.json), [case journal](evidence/heldout-reset/cases.jsonl), [all tables](evidence/heldout-reset/tables.md), [independent audit](evidence/heldout-reset/audit.json), [environment](evidence/heldout-reset/environment.json), [test log](evidence/heldout-reset/linux-tests.log) and [raw ledgers/logs](evidence/heldout-reset/raw-evidence.zip) are retained. The audit uses no production authorization, planner or fixture helpers: it checks SQLite effects and quota bindings, reconstructs capture provenance symbolically, derives report aggregates arithmetically, verifies source/frozen-plan hashes and recomputes paired summaries. It checks evidence consistency, not the truth of worker-reported timing or arbitrary-compromise containment.

The run uses Python 3.12.15 on Docker Linux aarch64, with the same pinned image, one-CPU quota, 256 MiB limit and 64-PID limit for the whole benchmark container. It is sequential, network-disabled and read-only apart from explicit output and temporary mounts. The CPU quota is not affinity pinning; other host activity and filesystem delays are uncontrolled. Observed cgroup settings and whole-run counters are retained. The whole-container peak was 96055296 bytes (91.61 MiB), with no memory-limit or OOM events; this does not establish memory pressure. Whole-run peak memory includes the accumulating evaluation report and cannot be attributed to one policy.

This is an honest synthetic process benchmark with a trusted public data recipe. The worker and controller share the benchmark container and output mount; this harness does not contain an arbitrarily compromised worker. The separate earlier Docker preservation checks used an isolated worker without a report-store mount. They are different evidence. Maximum retained fixture data and worker high-water RSS do not establish physical erasure, memory pressure or whole-service efficiency.

All releases here occur behind a final batch barrier. Logical-position permission events happen at different wall-clock times under different policies, and a before-capture hook runs after a scan returns. The run does not evaluate real arrival rates, wall-clock revocation latency, admission or deadlines. The [temporal audit design](research/temporal-authority-audit.md) specifies the history and outcome semantics needed before removing that barrier.

Groundhog is absent from this matrix because the published real integration attempts remain unstable. It is not represented by a modeled or fork cost, no earlier failure is omitted, and no comparison against successful-only Groundhog cases is claimed. The [new prior-art check](research/heldout-prior-art.md) reinforces that buffered output, epochs, selective replay and isolated warm state have close precedents. Neither the threshold nor this exact minimax implementation is claimed as an invention.
