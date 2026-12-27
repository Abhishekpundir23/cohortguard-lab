# CohortGuard continuation

Updated 27 December 2026. The user authorized ongoing defensive research, implementation, tests, commits and normal pushes to `Abhishekpundir23/cohortguard-lab`. The local automation resumes the originating chat every hour. Runs depend on the device, local execution environment and mounted workspace being available.

## Current evidence

- Immutable escrow and current-authority release are implemented. The latest completed prototype suite has 150 passing Linux tests. The earlier Docker preservation demonstration passed 18 checks.
- The initial completed 200-case process experiment released all 560 still-authorized reports and no forbidden effects. Its candidate did not consistently beat simple reactive recovery on time. See `PRESERVATION_RESULTS.md`.
- Real Groundhog was tested locally and on native hosted x86. The integration remains unstable; bounded interpreter and FFI diagnostics did not resolve it. Preserve these failures. Do not repeat them without a specific new reason or claim comparative speedups from incomplete runs.
- Novelty is unproven. Ordinary taint, escrow, selective replay, isolation, caching and exhaustive optimization are not claimed as inventions.
- The preregistered larger-state screening is complete: 60/60 cases, 300/300 authorized reports committed, zero forbidden effects, source hashes unchanged. See `STATEFUL_RESULTS.md` and `evidence/stateful-screening/`. The worker retains real source-dependent payloads; cache materialization is charged per epoch. This is an honest synthetic performance fixture, not a containment test or a memory-pressure benchmark.
- Five of six profile/engine groups chose existing policies. The distinct fresh-process 2048 KiB plan reduced late-revocation time but increased unchanged-trace time. A post-hoc threshold (reset before task i > 0 when its calibrated warm task cost exceeds reset cost) reproduces all six candidate cut sets. This undermines attributing the screening result to full optimization; it does not prove general equivalence.
- The completed 648-case holdout provided no evidence of distinctive value for the static optimizer: all six engine/queue plans matched simple measured policies. See `HELDOUT_RESULTS.md`; keep this negative result when proposing the next mechanism.

## Active milestone

Preregister the first wall-clock experiment and build its schedule and measurement checks **before collecting comparative performance data**. Start from the [deadline fixture](DEADLINE_RESULTS.md) and [fairness requirements](research/temporal-authority-audit.md#event-traces-and-fair-comparisons). Use one independent monotonic schedule of arrivals and revocations per trace. Record each nominal time, actual dispatch, authority sequence and observed return. Bound the time of a revocation with its invocation and return. If a deadline falls inside that interval, preserve the uncertainty. Do not reuse the deterministic tick rule to resolve a physical race.

First test the harness on an injected clock with delayed policy application and overlapping report execution. Prove future events stay hidden from the scheduler. Check that two dummy dispatchers with different processing delays receive identical offers and planned permissions, and that rejected, failed and uncertain work stays visible. Record whole-container CPU and memory including startup, retained workers, planning, repair and escrow. Use an instrumentation-only smoke run to verify resource counters. Freeze trace generation, admission rules, budgets, concurrency, repetition counts, calibration and failure handling before measuring policies.

## Later research

- Compare reactive repair, source affinity and earliest deadline first under the same grants, escrow, admission, concurrency, information and recovery opportunities. Consider a candidate that uses remaining time and captured exposures to decide which reports to regenerate first. Test whether it makes decisions a simpler rule cannot reproduce. Keep the release gate independent.
- Keep the exact static planner as a bounded reference. Its measured partitions all matched simple baselines. Any new scheduling proposal needs a distinct testable capability, a fresh holdout and a primary-source review. Preserve the Groundhog limitations above.

## Last completed milestone

On 27 December the [deadline experiment](DEADLINE_RESULTS.md) extended the [ordered authority ledger](TEMPORAL_RESULTS.md) with an independent, read-only accounting pass over the ledger and a fixed broker trace. The measured source is [f3e4b4b](https://github.com/Abhishekpundir23/cohortguard-lab/commit/f3e4b4b969d2ff9e21c6efdb41ddf833764f6f00). All [150 Linux tests](evidence/deadline/linux-tests.log) passed, including 380 five-tick histories.

Each engine recorded 12 offers, 11 admissions and seven stored effects. Three had timely original replies and complete recorded authority. Five definite misses include a rejected report and a lost response to a call that began too late. Two tasks were canceled, one had unknown timing despite a timely retry and one timely response had disputed origins. Both engines recovered an authorized B1 report in a fresh worker. Both archived ledgers replayed successfully. The deadlines and response loss were scripted. No scheduling advantage or novelty follows.

Run `python3 -B evidence/deadline/replay.py` to check the saved evidence against the measured source. See the [reproduction guide](DEADLINE_RESULTS.md#reproduction), [container settings and hashes](evidence/deadline/environment.json) and [prior-art review](research/deadline-prior-art.md). Preserve the earlier [720 authority-order checks](TEMPORAL_RESULTS.md) and their distinct threat model.

## Each scheduled run

Inspect Git status, current remote state and recent evidence before editing. Preserve unrelated work; use an isolated worktree when necessary. Select one substantive unfinished milestone and record the exact commands, source revisions, results, limits and next step here. Avoid repeating completed experiments or creating empty commits.

Before every publication commit and push, load the local `github-commit-identity` skill. Both author and committer must be `Abhishekpundir23 <74260202+Abhishekpundir23@users.noreply.github.com>`. Run its pre-commit and HEAD verifiers and inspect every newly authored commit in the push range. Do not add assistant attribution, rewrite existing history, force-push or publish credentials. Verify the remote SHA after pushing.

The relevant unit and integration checks must pass. Label experimental failures separately from passing product checks. Use only defensive, authorized fixtures. Do not contact others, purchase infrastructure or alter host security settings. Report unavailable storage, tools or authentication as a concrete blocker. Continue the hourly schedule until the user pauses or changes it.
