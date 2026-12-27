# CohortGuard continuation

Updated 27 December 2026. The user authorized ongoing defensive research, implementation, tests, commits and normal pushes to `Abhishekpundir23/cohortguard-lab`. The local automation resumes the originating chat every hour. Runs depend on the device, local execution environment and mounted workspace being available.

## Current evidence

- Immutable escrow and current-authority release are implemented. The latest completed prototype suite has 170 passing Linux tests. The earlier Docker preservation demonstration passed 18 checks.
- The initial completed 200-case process experiment released all 560 still-authorized reports and no forbidden effects. Its candidate did not consistently beat simple reactive recovery on time. See `PRESERVATION_RESULTS.md`.
- Real Groundhog was tested locally and on native hosted x86. The integration remains unstable; bounded interpreter and FFI diagnostics did not resolve it. Preserve these failures. Do not repeat them without a specific new reason or claim comparative speedups from incomplete runs.
- Novelty is unproven. Ordinary taint, escrow, selective replay, isolation, caching and exhaustive optimization are not claimed as inventions.
- The preregistered larger-state screening is complete: 60/60 cases, 300/300 authorized reports committed, zero forbidden effects, source hashes unchanged. See `STATEFUL_RESULTS.md` and `evidence/stateful-screening/`. The worker retains real source-dependent payloads; cache materialization is charged per epoch. This is an honest synthetic performance fixture, not a containment test or a memory-pressure benchmark.
- Five of six profile/engine groups chose existing policies. The distinct fresh-process 2048 KiB plan reduced late-revocation time but increased unchanged-trace time. A post-hoc threshold (reset before task i > 0 when its calibrated warm task cost exceeds reset cost) reproduces all six candidate cut sets. This undermines attributing the screening result to full optimization; it does not prove general equivalence.
- The completed 648-case holdout provided no evidence of distinctive value for the static optimizer: all six engine/queue plans matched simple measured policies. See `HELDOUT_RESULTS.md`; keep this negative result when proposing the next mechanism.

## Active milestone

Implement the baseline runner for the [preregistered wall-clock comparison](research/wall-clock-plan.md). **No comparative cases have been measured.** The [archive](evidence/wall-clock/control.zip) includes `run-001/matrix.json` with 108 planned cases. Use the exact original order, budgets, workload, policy definitions and failure rules. Test the runner on separate small fixtures before measuring that matrix. Keep all attempts and failures. Do not retune deadlines based on the instrumentation control.

Use [the shared publishers and timing rules](cohortguard/wall_clock.py) to give the scheduler an immutable view of only arrived recipes and observed changes. Add reactive FIFO, bounded source affinity and earliest deadline first, two lazy slots, one executing scan and the shared clean repair path. Use the same grants, in-flight permission checks, captures and release gate in every arm. Verify with an injected clock that selection differs on deliberately chosen queues, evictions and repairs are charged, and a slow revoke cannot improve the primary count. Keep rejected, failed, withdrawn and uncertain offers visible. Keep caller delivery order separate from ledger order.

Build a per-case coordinator with a 60-second external watchdog, durable partial output and one fresh container per case. Bind original calls to audited effects and actual revocations by sequence and generation. Capture resource counters and setup costs for the whole service. The [control](cohortguard/wall_smoke.py) has a deliberate hold, one worker and a fixed three-report evidence checker. Do not use that forced hold or assume its ledger shape in the comparison. Extend the independent replay to arbitrary case histories and test its failure paths. If verification is incomplete, keep the matrix unmeasured.

## Later research

- Run the frozen baseline experiment after the harness checks pass. Pair only within the preregistered blocks and preserve all failures and inconclusive results. Compare both actual timely authorizations and the conservative count excluding acknowledgments at or after any scheduled origin withdrawal.
- Test a future candidate only after identifying a decision that simpler policies cannot reproduce. The prior static optimizer matched simpler partitions. Include remaining-slack and locality controls, compare with exposure information removed from scheduling alone, check primary prior art and reserve a separate holdout. Groundhog remains unresolved.

## Last completed milestone

On 27 December the [wall-clock instrumentation check](WALL_CLOCK_RESULTS.md) used [source f5b2dd7](https://github.com/Abhishekpundir23/cohortguard-lab/commit/f5b2dd79fd56bfd85f0ec0fa36276ae6964d4cc4). All [170 Linux tests](evidence/wall-clock/linux-tests.log) passed. Two simulated dispatchers observed the same six offers despite different processing delays. They preserved uncertainty for a deadline inside a revocation interval. The real single-worker control refused a mixed copy and regenerated its still-authorized report. All three releases were acknowledged by the control deadlines. The 18-event ledger replayed successfully. Whole-container peak memory was 46.35 MiB with 256 MiB available. No scheduling advantage is established.

See the [reproduction guide](WALL_CLOCK_RESULTS.md#reproduce), [raw observations](evidence/wall-clock/observations.json), [environment and hashes](evidence/wall-clock/environment.json) and [prior art](research/wall-clock-prior-art.md). Retain the earlier [deadline fixture](DEADLINE_RESULTS.md) and [temporal audit](TEMPORAL_RESULTS.md) as distinct logical correctness checks.

## Each scheduled run

Inspect Git status, current remote state and recent evidence before editing. Preserve unrelated work; use an isolated worktree when necessary. Select one substantive unfinished milestone and record the exact commands, source revisions, results, limits and next step here. Avoid repeating completed experiments or creating empty commits.

Before every publication commit and push, load the local `github-commit-identity` skill. Both author and committer must be `Abhishekpundir23 <74260202+Abhishekpundir23@users.noreply.github.com>`. Run its pre-commit and HEAD verifiers and inspect every newly authored commit in the push range. Do not add assistant attribution, rewrite existing history, force-push or publish credentials. Verify the remote SHA after pushing.

The relevant unit and integration checks must pass. Label experimental failures separately from passing product checks. Use only defensive, authorized fixtures. Do not contact others, purchase infrastructure or alter host security settings. Report unavailable storage, tools or authentication as a concrete blocker. Continue the hourly schedule until the user pauses or changes it.
