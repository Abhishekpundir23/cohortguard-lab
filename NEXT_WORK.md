# CohortGuard continuation

Updated 27 December 2026. The user authorized ongoing defensive research, implementation, tests, commits and normal pushes to `Abhishekpundir23/cohortguard-lab`. The local automation resumes the originating chat every hour. Runs depend on the device, local execution environment and mounted workspace being available.

## Current evidence

- Immutable escrow and current-authority release are implemented. The latest completed prototype suite has 198 passing Linux tests. The earlier Docker preservation demonstration passed 18 checks.
- The initial completed 200-case process experiment released all 560 still-authorized reports and no forbidden effects. Its candidate did not consistently beat simple reactive recovery on time. See `PRESERVATION_RESULTS.md`.
- Real Groundhog was tested locally and on native hosted x86. The integration remains unstable; bounded interpreter and FFI diagnostics did not resolve it. Preserve these failures. Do not repeat them without a specific new reason or claim comparative speedups from incomplete runs.
- Novelty is unproven. Ordinary taint, escrow, selective replay, isolation, caching and exhaustive optimization are not claimed as inventions.
- The preregistered larger-state screening is complete: 60/60 cases, 300/300 authorized reports committed, zero forbidden effects, source hashes unchanged. See `STATEFUL_RESULTS.md` and `evidence/stateful-screening/`. The worker retains real source-dependent payloads; cache materialization is charged per epoch. This is an honest synthetic performance fixture, not a containment test or a memory-pressure benchmark.
- Five of six profile/engine groups chose existing policies. The distinct fresh-process 2048 KiB plan reduced late-revocation time but increased unchanged-trace time. A post-hoc threshold (reset before task i > 0 when its calibrated warm task cost exceeds reset cost) reproduces all six candidate cut sets. This undermines attributing the screening result to full optimization; it does not prove general equivalence.
- The completed 648-case holdout provided no evidence of distinctive value for the static optimizer: all six engine/queue plans matched simple measured policies. See `HELDOUT_RESULTS.md`; keep this negative result when proposing the next mechanism.

## Active milestone

Run and analyze the [preregistered 108-case wall-clock baseline comparison](research/wall-clock-plan.md). **None of its cases has run yet.** The [runner verification](BASELINE_RUNNER_RESULTS.md) used six separate five-offer controls. Exclude those controls from the comparison. Keep the implementation at [267a4cc](https://github.com/Abhishekpundir23/cohortguard-lab/commit/267a4cc9ff06305438d70868f6e412c77a24f3e1) for measurement unless a concrete defect requires a documented correction before measurement.

Before launching, inspect local work directories and committed evidence for any already started matrix. Use a new output directory for the first run. The host command is `python3 -B -m scripts.baseline_batch --matrix FRESH_DIRECTORY`. The runner checks the matrix against [the archived plan](evidence/wall-clock/control.zip), writes the manifest first and runs sequential fresh containers with the 60-second external watchdog. Retain all attempts. Do not repeat failed or interrupted cases or restart a partially completed comparison. Stop on inconsistent authority evidence. Inspect partial results if the command exits nonzero. Preserve setup delays, operational failures, admission counts, changed grants, origin sets, original acknowledgments, policy time and resource counters.

For a completed batch, use `python3 -B -m scripts.baseline_batch --verify DIRECTORY` and compare the regenerated output. Build a separate aggregation and validation pass. Use the 36 preregistered blocks of three cases. Show raw pair differences, wins, ties and losses, missing blocks, failures, splits by engine, source order and revocation profile. Compare actual timely authorizations and the stricter count excluding acknowledgments at or after any scheduled origin withdrawal. Include per-source outcomes, late, withdrawn and uncertain work, every change delay, CPU and memory peaks. Report no ranking from successful cases alone. Retain negative results. Record the exact source, pinned image, commands, logs, raw evidence and replayable summary.

## Later research

- Test a future candidate only after identifying a decision that simpler policies cannot reproduce. The prior static optimizer matched simpler partitions. Include remaining-slack and locality controls, compare with exposure information removed from scheduling alone, check primary prior art and reserve a separate holdout. Groundhog remains unresolved.

## Last completed milestone

On 27 December the [baseline runner](BASELINE_RUNNER_RESULTS.md) implemented reactive FIFO, bounded source affinity and earliest deadline first, two lazy slots, independent event delivery, one clean collateral repair, transaction-local denial evidence, isolated per-case execution and independent replay. All [198 Linux tests](evidence/baseline-runner/linux-tests.log) passed. The six verification containers completed and were removed. The [archived verification batch](evidence/baseline-runner/checks.zip) reproduced its saved summary exactly. Of 30 offered reports, 24 were stored, 18 had timely acknowledgments and 17 met the stricter comparison rule. Four mixed denials led to clean releases. Two were late. No performance ranking follows from these fixtures.

See the [reproduction guide](BASELINE_RUNNER_RESULTS.md#reproduce), [commands and hashes](evidence/baseline-runner/environment.json), [clock instrumentation](WALL_CLOCK_RESULTS.md) and [prior art](research/wall-clock-prior-art.md). Retain the [deadline fixture](DEADLINE_RESULTS.md) and [temporal audit](TEMPORAL_RESULTS.md) as distinct logical correctness checks.

## Each scheduled run

Inspect Git status, current remote state and recent evidence before editing. Preserve unrelated work; use an isolated worktree when necessary. Select one substantive unfinished milestone and record the exact commands, source revisions, results, limits and next step here. Avoid repeating completed experiments or creating empty commits.

Before every publication commit and push, load the local `github-commit-identity` skill. Both author and committer must be `Abhishekpundir23 <74260202+Abhishekpundir23@users.noreply.github.com>`. Run its pre-commit and HEAD verifiers and inspect every newly authored commit in the push range. Do not add assistant attribution, rewrite existing history, force-push or publish credentials. Verify the remote SHA after pushing.

The relevant unit and integration checks must pass. Label experimental failures separately from passing product checks. Use only defensive, authorized fixtures. Do not contact others, purchase infrastructure or alter host security settings. Report unavailable storage, tools or authentication as a concrete blocker. Continue the hourly schedule until the user pauses or changes it.
