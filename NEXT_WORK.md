# CohortGuard continuation

Updated 27 December 2026. The user authorized ongoing defensive research, implementation, tests, commits and normal pushes to `Abhishekpundir23/cohortguard-lab`. The local automation resumes the originating chat every hour. Runs depend on the device, local execution environment and mounted workspace being available.

## Current evidence

- Immutable escrow and current-authority release are implemented. The latest completed prototype suite has 218 passing Linux tests. The earlier Docker preservation demonstration passed 18 checks.
- The initial completed 200-case process experiment released all 560 still-authorized reports and no forbidden effects. Its candidate did not consistently beat simple reactive recovery on time. See `PRESERVATION_RESULTS.md`.
- Real Groundhog was tested locally and on native hosted x86. The integration remains unstable; bounded interpreter and FFI diagnostics did not resolve it. Preserve these failures. Do not repeat them without a specific new reason or claim comparative speedups from incomplete runs.
- Novelty is unproven. Ordinary taint, escrow, selective replay, isolation, caching and exhaustive optimization are not claimed as inventions.
- The preregistered larger-state screening is complete: 60/60 cases, 300/300 authorized reports committed, zero forbidden effects, source hashes unchanged. See `STATEFUL_RESULTS.md` and `evidence/stateful-screening/`. The worker retains real source-dependent payloads; cache materialization is charged per epoch. This is an honest synthetic performance fixture, not a containment test or a memory-pressure benchmark.
- Five of six profile/engine groups chose existing policies. The distinct fresh-process 2048 KiB plan reduced late-revocation time but increased unchanged-trace time. A post-hoc threshold (reset before task i > 0 when its calibrated warm task cost exceeds reset cost) reproduces all six candidate cut sets. This undermines attributing the screening result to full optimization; it does not prove general equivalence.
- The completed 648-case holdout provided no evidence of distinctive value for the static optimizer: all six engine/queue plans matched simple measured policies. See `HELDOUT_RESULTS.md`; keep this negative result when proposing the next mechanism.

## Active milestone

Test whether **remembering an evicted source changes which worker should receive a new report**. The [placement results](PLACEMENT_RESULTS.md) failed to establish a robust advantage for the weighted rule. Do not tune its weights on the existing grids or advance it to a timing comparison. The 108-case baseline matrix is complete. Keep its input modules and archived measurements replayable.

1. Build the [paired histories](research/placement-prior-art.md#next-falsification) in a separate deterministic fixture. Both workers must actually read and then evict the old payload without retiring their epoch. Match cache keys, worker ages, warm-up charges, ready work, origin counts and access terms. Prove on the SQLite ledger that the earlier generation still contributes to every applicable capture. No controller may discard exposure just because the cache entry disappeared.
2. Hold EDF order fixed. Give the scheduler only currently available facts. Compare active exposure identities with a view restricted to warm keys and counts, next use, both previous loss rules, and proactive reset of either slot. Test all choices with identical grants, escrow, source checks, event publication and one same-slot clean retry. Record canceled and late work, along with both timing wins and losses.
3. Require a pair of reachable states where the best action strictly changes with exposure identity and saves a timely authorized acknowledgment. Include no change, mirrored targets, later withdrawals, source permutations and a simple reset comparison. Preserve a negative result if fewer origins, warm keys or fixed resets suffice. Freeze a separate holdout before any later wall-clock comparison.

## Last completed milestone

The [worker-placement study](PLACEMENT_RESULTS.md) evaluated 11,520 three-report queues and 9,240 exploratory four-report queues. The weighted rule matched reload first on every three-report queue. It changed 136 choices in the longer grid, gained 136 credits in its modeled branches and lost 188 on shifted withdrawals. This timing sensitivity and the overlap between warm keys and tracked origins limit the result.

The [80 diagnostic cases](evidence/placement/raw.zip) exercised 4 MiB generations, real report computation and SQLite with synthetic time. Replay verified 432 authorized releases from 520 offers, 311 timely. A clock reference kept old caches alive until cyclic collection. After removing it, all 80 ledgers and traces were identical. The interrupted trace writer is preserved separately. See [commands and source hashes](evidence/placement/environment.json) and [218 passing Linux tests](evidence/placement/linux-tests.log).

The earlier [108-case baseline comparison](BASELINE_RESULTS.md) ran once with no replacements. The independent SQLite check agreed on 670 releases, 310 timely acknowledgments and 305 strict credits. Four of 39 clean repairs earned credit. It remains separate from this logical study.

## Each scheduled run

Inspect Git status, current remote state and recent evidence before editing. Preserve unrelated work; use an isolated worktree when necessary. Select one substantive unfinished milestone and record the exact commands, source revisions, results, limits and next step here. Avoid repeating completed experiments or creating empty commits.

Before every publication commit and push, load the local `github-commit-identity` skill. Both author and committer must be `Abhishekpundir23 <74260202+Abhishekpundir23@users.noreply.github.com>`. Run its pre-commit and HEAD verifiers and inspect every newly authored commit in the push range. Do not add assistant attribution, rewrite existing history, force-push or publish credentials. Verify the remote SHA after pushing.

The relevant unit and integration checks must pass. Label experimental failures separately from passing product checks. Use only defensive, authorized fixtures. Do not contact others, purchase infrastructure or alter host security settings. Report unavailable storage, tools or authentication as a concrete blocker. Continue the hourly schedule until the user pauses or changes it.
