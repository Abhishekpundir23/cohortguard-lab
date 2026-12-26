# Preregistered larger-state screening

Recorded 26 December 2026, before collecting the new measurements. This is a screening experiment, not a representative production benchmark or a claim of novelty.

## Question and hypothesis

The previous worker retained tiny source markers and performed arithmetic independent of source contents. That cannot establish behavior with meaningful retained state. Does accounting for source-cache materialization change reset/replay choices, and does the resulting bounded objective improve measured completion on a larger source-dependent report fixture?

The candidate may lose: cheap warm forks, costly planning, repeated materialization, metadata bookkeeping or no revocation can make simple policies faster. A smaller modeled objective alone is not an empirical win.

## Fixed first screening

- One six-report queue: sources `A B C A B C`, work passes `1 8 1 1 8 1`.
- Three payload profiles per source: a 64-byte control (parameter 0 KiB), 256 KiB, and 2048 KiB. Positive sizes refer to actual immutable retained byte payload, not requested virtual address space.
- Two event profiles: no permission change, or revoke A after all six initial artifacts are captured and before any report commits.
- Five policies: reset every task, reset at source boundaries, fixed pairs, reactive-only reset and the exact experimental minimax partitioner.
- Two real process engines: fresh Python processes and a pristine-parent warm fork fixture. One screening repeat, totaling 60 cases. Groundhog is explicitly excluded because the existing integration is unresolved; it is not replaced with a model.
- Same common authorized recipient, task order, artifact granularity, current-grant checks, caching implementation and shared repair rule for every arm. Expected results are computed before the timed execution; SQLite effects and frozen origins are checked independently afterward.

The synthetic payload pattern depends on the source and contains nonzero data. The report scans the retained bytes and returns aggregates. This exercises actual materialization and scan work; it is not external/customer input or an arbitrary-compromise test. Report generation, source-cache reuse and reset behavior are directly observed in the honest fixture.

## Cost model to test

Materialization depends on reset placement. Charge each source once per initial epoch, plus every report scan and each reset. After a single source revocation, count only otherwise-authorized reports contaminated by that source. Reuse the final clean epoch's source cache when possible; otherwise reset once for the repair batch. Charge missing repair-source materialization and all repair scans. Optimize initial cost plus worst-case collateral repair over the unknown revoked source.

This is a new candidate formulation in this project, not a claim that cache-aware minimax planning is a new research invention. Exhaustive search is bounded, with an independent small-case oracle. The cost model assumes one end-barrier revocation and estimates runtime costs; it does not optimize deadlines or future arrivals.

Calibrate materialization, cold total task time, warm task time and reset separately on public calibration data. Preserve samples, use the same estimates for all policies, and freeze plans before selecting the event. The calibration is an approximation: content, allocator state and previously retained source count can influence costs. Report these limits rather than assuming the cost model is exact for the machine.

## Required measurements and interpretation

For each profile/engine/policy retain completion, preserved/replayed/canceled reports, forbidden effects, resets, full and post-start time including planning, materialization/scan CPU observations, effective retained payload bytes, worker peak RSS, escrow bytes, source hashes and failures. Journal individual cases. Do not pool memory profiles into one speedup, silently omit failures, or claim statistical significance from one repeat.

Worker `ru_maxrss` is a process high-water mark; it excludes the coordinator and reset-manager process tree. Effective payload bytes also exclude Python metadata and temporary allocations. Equal total-memory or production-efficiency claims require stronger accounting. See [Linux getrusage](https://man7.org/linux/man-pages/man2/getrusage.2.html).

After this fixed screening, preregister a reordered/mid-event holdout and deadline/admission experiment before adjusting policy choices. A useful result can be a falsified hypothesis or a concrete bottleneck, not necessarily a speedup.
