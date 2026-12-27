# CohortGuard continuation

Updated 27 December 2026. The user authorized ongoing defensive research, implementation, tests, commits and normal pushes to `Abhishekpundir23/cohortguard-lab`. The local automation resumes the originating chat every hour. Runs depend on the device, local execution environment and mounted workspace being available.

## Current evidence

- Immutable escrow and current-authority release are implemented. The latest completed prototype suite has 206 passing Linux tests. The earlier Docker preservation demonstration passed 18 checks.
- The initial completed 200-case process experiment released all 560 still-authorized reports and no forbidden effects. Its candidate did not consistently beat simple reactive recovery on time. See `PRESERVATION_RESULTS.md`.
- Real Groundhog was tested locally and on native hosted x86. The integration remains unstable; bounded interpreter and FFI diagnostics did not resolve it. Preserve these failures. Do not repeat them without a specific new reason or claim comparative speedups from incomplete runs.
- Novelty is unproven. Ordinary taint, escrow, selective replay, isolation, caching and exhaustive optimization are not claimed as inventions.
- The preregistered larger-state screening is complete: 60/60 cases, 300/300 authorized reports committed, zero forbidden effects, source hashes unchanged. See `STATEFUL_RESULTS.md` and `evidence/stateful-screening/`. The worker retains real source-dependent payloads; cache materialization is charged per epoch. This is an honest synthetic performance fixture, not a containment test or a memory-pressure benchmark.
- Five of six profile/engine groups chose existing policies. The distinct fresh-process 2048 KiB plan reduced late-revocation time but increased unchanged-trace time. A post-hoc threshold (reset before task i > 0 when its calibrated warm task cost exceeds reset cost) reproduces all six candidate cut sets. This undermines attributing the screening result to full optimization; it does not prove general equivalence.
- The completed 648-case holdout provided no evidence of distinctive value for the static optimizer: all six engine/queue plans matched simple measured policies. See `HELDOUT_RESULTS.md`; keep this negative result when proposing the next mechanism.

## Active milestone

Prototype and falsify **one online choice of worker** in a deterministic, separate scheduling fixture. Read the [completed baseline comparison](BASELINE_RESULTS.md) and [prior art](research/wall-clock-prior-art.md#which-warm-worker-can-afford-to-share) first. Do not relaunch the frozen matrix. Its 108 attempts are complete.

1. Start with two workers that have legally served A and B separately. Make the warm-up reachable and charge its cost equally. The current shared policy fills one eligible slot before starting a second, so this state needs an explicit common placement rule in the new fixture. Offer a third input C and several ready A and B reports. Keep task order fixed by earliest deadline first (EDF). Allow every scheduling rule the same legal placement choices.
2. For each possible placement of C, count the downstream timely reports lost if a source in the resulting worker is withdrawn. Evaluate no change and each possible single withdrawal using only the current view and the same cost estimates. Never pass future arrivals, actual withdrawal targets or trigger times to a scheduler. Keep the authority gate independent and give all arms the same escrow, event publication and one clean repair.
3. Compare with EDF plus affinity, simple warm reuse, remaining slack, protecting the tightest warm task, protecting the most queued work and the identical estimator with exposure information removed from scheduling only. Rotate source labels, mirror withdrawal targets and include unchanged grants. Seek a reachable pair where the decisions diverge and an authorized acknowledgment is saved. Record losses as well as wins. Reject the added complexity if a simpler rule reproduces the decision or the gain depends on seeing the future.
4. Treat synthetic costs as a logic check. If it survives, freeze a separate held-out comparison before timing it, with measured estimates from independent calibration, complete startup and policy charges, the same resource ceilings and the original strict metric. Do not use the 108 completed cases as a holdout or silently change the measured modules needed for replay.

## Last completed milestone

On 27 December the [preregistered baseline comparison](research/wall-clock-plan.md) completed 108/108 cases with no replacements, no failures and no unauthorized effects found. Archived data reproduced the saved summary and all seven tables. The independent SQLite check agreed on 670 releases, 310 timely acknowledgments and 305 strict credits. Only four of 39 clean repairs earned credit. EDF led source affinity by 26 credits overall and by one with changed permissions. The three baselines do not establish novelty or general superiority.

See [results and replay commands](BASELINE_RESULTS.md), [measurement and analysis revisions](evidence/wall-clock-matrix/environment.json), [raw evidence](evidence/wall-clock-matrix/raw.zip) and [206 passing Linux tests](evidence/wall-clock-matrix/linux-tests.log). Keep the [runner verification](BASELINE_RUNNER_RESULTS.md), [clock control](WALL_CLOCK_RESULTS.md), [deadline fixture](DEADLINE_RESULTS.md) and [temporal audit](TEMPORAL_RESULTS.md) separate.

## Each scheduled run

Inspect Git status, current remote state and recent evidence before editing. Preserve unrelated work; use an isolated worktree when necessary. Select one substantive unfinished milestone and record the exact commands, source revisions, results, limits and next step here. Avoid repeating completed experiments or creating empty commits.

Before every publication commit and push, load the local `github-commit-identity` skill. Both author and committer must be `Abhishekpundir23 <74260202+Abhishekpundir23@users.noreply.github.com>`. Run its pre-commit and HEAD verifiers and inspect every newly authored commit in the push range. Do not add assistant attribution, rewrite existing history, force-push or publish credentials. Verify the remote SHA after pushing.

The relevant unit and integration checks must pass. Label experimental failures separately from passing product checks. Use only defensive, authorized fixtures. Do not contact others, purchase infrastructure or alter host security settings. Report unavailable storage, tools or authentication as a concrete blocker. Continue the hourly schedule until the user pauses or changes it.
