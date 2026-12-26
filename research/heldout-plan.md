# Frozen held-out reset-policy comparison

Registered 26 December 2026 after the initial screening, before collecting the following measurements. The queues below are manually specified holdouts, not independent customer traces. The existing exact planner and the post-hoc threshold from `STATEFUL_RESULTS.md` are frozen. No parameter fitting or optimizer change is permitted after these observations begin.

## Question

Does the cache-aware minimax partitioner preserve more authorized work or reduce observed completion time than a simple calibrated threshold on different source orders and permission changes? The threshold resets before task `i > 0` exactly when its calibrated warm task cost is greater than reset cost; equality does not reset. It uses neither future events nor source identity to choose cuts. Both policies use the same cache, grants, immutable escrow and shared repair rule.

## Fixed matrix

Every task has a distinct ID, one required source and the same authorized recipient. Sources occur twice per queue. No task reordering is allowed inside an arm.

| Queue | Sources in order | Full-report scan passes |
|---|---|---|
| clustered | `A A B B C C` | `1 8 1 8 1 8` |
| reordered | `C A B C A B` | `8 1 1 1 8 1` |
| repeated | `A B A C B C` | `1 1 8 1 1 8` |

Use exactly 2048 KiB of immutable payload per source, as in the earlier larger screening profile. This comparison holds payload size fixed and changes ordering, cost association and events. It is not a memory-pressure experiment.

The six events are: unchanged; A revoked after capture 6; B revoked after capture 6; C revoked after capture 6; A revoked at task position 3 after computation returns but before capture; and A revoked after capture-position 2 followed by B after capture-position 4. Event positions refer to original queue positions even if a task is canceled. The before-capture event is a capture-time permission race, not an interruption inside computation. Events occur at equal logical positions across policies, not equal wall-clock times. All commits remain behind the batch barrier, so current final-grant validation is appropriate.

Run six policies: exact minimax, the frozen threshold, reactive-only, reset-each, source-boundary and fixed pairs. Run actual fresh-process and warm-fork engines. Three repeats give **648 cases**: 3 queues × 6 events × 6 policies × 2 engines × 3 repeats. Each six-event set has 24 authorized reports, giving **2592 expected authorized commits** overall. Cancellation of tasks requiring a revoked source is not a missed legitimate completion. Groundhog remains excluded because of the previously published integration failures; no modeled reset substitutes for it.

## Calibration and order

Use the existing cold/warm calibration: five pairs each for one and eight passes, with a reset after each pair, on public calibration labels. One calibration per engine is shared by all policies, queues and repeats. Its reset samples retain one source, which is an approximation for epochs containing several sources. Record every sample and cost; do not refit them during the run.

Freeze all six policy plans for all six engine/queue groups before constructing or executing the event cases. Save a separate plan file before the first case. Policy interfaces receive queue and calibration only. Their source code does not receive future event choice. The known queue is available to every policy; this is not an online-arrival scheduler.

For each repeat, deterministically shuffle the 36 engine/queue/event blocks with seed `2026122617 + repeat`. Within each block shuffle the six policies using that same random generator. This keeps paired treatments adjacent while varying order. Run sequentially under the same one-CPU quota, 256 MiB entire-container limit, 64-PID limit, network-disabled/read-only settings, pinned Python Linux image and shared filesystem. The CPU quota is not CPU affinity pinning, and other host activity is uncontrolled. Calibration and expected-content oracle work are outside individual timed cases; whole-driver wall time includes them but no separate oracle-duration measurement is claimed.

Charge each case its policy's measured plan-construction time even though the frozen plan is reused, and retain full setup/startup-inclusive and post-start completion times. Scoring diagnostics are included in plan construction for every arm. The existing frozen partitions are not replanned after events; every arm still receives the same mandatory clean reset and authorized repair opportunities from the shared executor. This deliberately tests robustness outside the exact planner's single-late-revocation model.

## Evidence, interpretation and stop rules

Journal every case start and completion/failure, checkpoint progress, retain raw synthetic ledgers and logs, and verify Python source hashes before and after. An unexpected application error is recorded and fails run completeness; continue independent cases when possible. Stop on an authorization violation, source change or infrastructure failure, retaining the incomplete evidence. Do not substitute or silently rerun failed observations. Tests may exercise smaller independent fixtures before measurement; they are not performance results from this matrix.

For each engine/queue/event/policy report all three observations, descriptive median/min/max, preserved/repaired/canceled reports, forbidden effects, resets, materializations, payload bytes, worker high-water RSS and failures. Pair the candidate with each baseline by engine, queue, event and repeat. Report all individual time ratios and their median per engine/queue/event/baseline; a ratio below one favors the candidate. Missing or failed pairs cannot be treated as wins or omitted from completeness counts. Show cut-set equality separately: equal partitions cannot establish a different scheduling mechanism.

Do not pool the event mix into a production speedup or infer statistical significance from three repeats. Show unchanged-work penalties, source-specific losses and unfavorable cases. Do not claim a general advantage over the threshold unless the complete paired evidence shows repeatable benefits on distinct partitions without hiding tradeoffs. This is a descriptive gate, not a preregistered statistical superiority test. Any policy change prompted by this holdout needs a fresh holdout.

The enforcement boundary remains independent of optimization. Honest synthetic recipe generation and worker-reported resource counters do not establish malicious-worker containment, physical erasure, whole-service memory efficiency, realistic arrival/deadline behavior or novelty. The next experiment must define temporal authorization semantics before changing the batch commit barrier.
