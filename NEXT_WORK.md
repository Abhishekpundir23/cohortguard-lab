# CohortGuard continuation

Updated 28 December 2026. The user authorized ongoing defensive research, implementation, tests, commits and normal pushes to `Abhishekpundir23/cohortguard-lab`. The local automation resumes the originating chat every hour. Runs depend on the device, local execution environment and mounted workspace being available.

## Current evidence

- Immutable escrow and current-authority release are implemented. The latest completed prototype suite has 228 passing Linux tests. The earlier Docker preservation demonstration passed 18 checks.
- The initial completed 200-case process experiment released all 560 still-authorized reports and no forbidden effects. Its candidate did not consistently beat simple reactive recovery on time. See `PRESERVATION_RESULTS.md`.
- Real Groundhog was tested locally and on native hosted x86. The integration remains unstable; bounded interpreter and FFI diagnostics did not resolve it. Preserve these failures. Do not repeat them without a specific new reason or claim comparative speedups from incomplete runs.
- Novelty is unproven. Ordinary taint, escrow, selective replay, isolation, caching and exhaustive optimization are not claimed as inventions.
- The preregistered larger-state screening is complete: 60/60 cases, 300/300 authorized reports committed, zero forbidden effects, source hashes unchanged. See `STATEFUL_RESULTS.md` and `evidence/stateful-screening/`. The worker retains real source-dependent payloads; cache materialization is charged per epoch. This is an honest synthetic performance fixture, not a containment test or a memory-pressure benchmark.
- Five of six profile/engine groups chose existing policies. The distinct fresh-process 2048 KiB plan reduced late-revocation time but increased unchanged-trace time. A post-hoc threshold (reset before task i > 0 when its calibrated warm task cost exceeds reset cost) reproduces all six candidate cut sets. This undermines attributing the screening result to full optimization; it does not prove general equivalence.
- The completed 648-case holdout provided no evidence of distinctive value for the static optimizer: all six engine/queue plans matched simple measured policies. See `HELDOUT_RESULTS.md`; keep this negative result when proposing the next mechanism.

## Active milestone

Test whether the identity of an evicted source helps **even when every worker has read another pending source**. The [two-slot experiment](EVICTION_RESULTS.md) shows a gap against matched warm keys and counts, but one overlap bit identifies the entire pair. Do not promote that rule to a timing trial or tune it on the existing queues.

1. Use three warm homes A, B and E. In one history let their evicted reads be B, E, A and in the other E, A, B. Every home is pending, every worker overlaps once, and every source appears on two workers. Match worker age, read counts, grant terms, charges, last access per source if possible, service and deadlines. One way to align recency is to refresh all three homes in a fixed order after eviction. Keep all reads in the same epochs. Check the match on ledger prefixes.
2. Fix a new C report and a ready queue using all three homes. Compare all six placements including clean resets, a best common decision given counts and overlap, next use, most work, and simple rules using the deadline or work of the evicted partner. Freeze the grid, weights and tie rules before inspecting the results. Keep grants, escrow, publication order, read checks and one clean retry identical. Test no change and mirrored early and later events. Include individual losses and changes under different tie choices.
3. Look for disjoint optimal actions with an actual deadline gain. Two known histories can still be encoded by a single identifying bit. Limit any claim to the controls actually matched. If a smaller rule explains the effect, retain it. Verify diagnostic witnesses with real source scans and audited SQLite, and require a separately frozen holdout before considering wall-clock trials.

## Last completed milestone

The [eviction experiment](EVICTION_RESULTS.md) completed 12,096 pairs. The best action sets were disjoint in 3,732, with 3,526 unique switches. History earned 856,572 timely reports against 851,158 for the best common decision under the modeled mix. One bit reproduced every selection. Most pending work won by 7,746 when changes came later. The [208 diagnostic ledgers](evidence/eviction/raw.zip) recorded 1,016 releases, 836 timely, including six timely repairs. No unauthorized release was found. See [source revision and commands](evidence/eviction/environment.json), [recount](evidence/eviction/recount.json) and [228 passing Linux tests](evidence/eviction/linux-tests.log).

## Earlier comparisons

The [worker-placement study](PLACEMENT_RESULTS.md) evaluated 11,520 three-report queues and 9,240 exploratory four-report queues. The weighted rule matched reload first on every three-report queue. It changed 136 choices in the longer grid, gained 136 credits in its modeled branches and lost 188 on shifted withdrawals. This timing sensitivity and the overlap between warm keys and tracked origins limit the result.

The [80 diagnostic cases](evidence/placement/raw.zip) exercised 4 MiB generations, real report computation and SQLite with synthetic time. Replay verified 432 authorized releases from 520 offers, 311 timely. A clock reference kept old caches alive until cyclic collection. After removing it, all 80 ledgers and traces were identical. The interrupted trace writer is preserved separately. See [commands and source hashes](evidence/placement/environment.json) and [218 passing Linux tests](evidence/placement/linux-tests.log).

The earlier [108-case baseline comparison](BASELINE_RESULTS.md) ran once with no replacements. The independent SQLite check agreed on 670 releases, 310 timely acknowledgments and 305 strict credits. Four of 39 clean repairs earned credit. It remains separate from this logical study.

## Each scheduled run

Inspect Git status, current remote state and recent evidence before editing. Preserve unrelated work; use an isolated worktree when necessary. Select one substantive unfinished milestone and record the exact commands, source revisions, results, limits and next step here. Avoid repeating completed experiments or creating empty commits.

Before every publication commit and push, load the local `github-commit-identity` skill. Both author and committer must be `Abhishekpundir23 <74260202+Abhishekpundir23@users.noreply.github.com>`. Run its pre-commit and HEAD verifiers and inspect every newly authored commit in the push range. Do not add assistant attribution, rewrite existing history, force-push or publish credentials. Verify the remote SHA after pushing.

The relevant unit and integration checks must pass. Label experimental failures separately from passing product checks. Use only defensive, authorized fixtures. Do not contact others, purchase infrastructure or alter host security settings. Report unavailable storage, tools or authentication as a concrete blocker. Continue the hourly schedule until the user pauses or changes it.
