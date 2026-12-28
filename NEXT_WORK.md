# CohortGuard continuation

Updated 28 December 2026. The user authorized ongoing defensive research, implementation, tests, commits and normal pushes to `Abhishekpundir23/cohortguard-lab`. The local automation resumes the originating chat every hour. Runs depend on the device, local execution environment and mounted workspace being available.

## Current evidence

- Immutable escrow and current-authority release are implemented. The latest completed prototype suite has 249 passing Linux tests. The earlier Docker preservation demonstration passed 18 checks.
- The initial completed 200-case process experiment released all 560 still-authorized reports and no forbidden effects. Its candidate did not consistently beat simple reactive recovery on time. See `PRESERVATION_RESULTS.md`.
- Real Groundhog was tested locally and on native hosted x86. The integration remains unstable; bounded interpreter and FFI diagnostics did not resolve it. Preserve these failures. Do not repeat them without a specific new reason or claim comparative speedups from incomplete runs.
- Novelty is unproven. Ordinary taint, escrow, selective replay, isolation, caching and exhaustive optimization are not claimed as inventions.
- The preregistered larger-state screening is complete: 60/60 cases, 300/300 authorized reports committed, zero forbidden effects, source hashes unchanged. See `STATEFUL_RESULTS.md` and `evidence/stateful-screening/`. The worker retains real source-dependent payloads; cache materialization is charged per epoch. This is an honest synthetic performance fixture, not a containment test or a memory-pressure benchmark.
- Five of six profile/engine groups chose existing policies. The distinct fresh-process 2048 KiB plan reduced late-revocation time but increased unchanged-trace time. A post-hoc threshold (reset before task i > 0 when its calibrated warm task cost exceeds reset cost) reproduces all six candidate cut sets. This undermines attributing the screening result to full optimization; it does not prove general equivalence.
- The completed 648-case holdout provided no evidence of distinctive value for the static optimizer: all six engine/queue plans matched simple measured policies. See `HELDOUT_RESULTS.md`; keep this negative result when proposing the next mechanism.

## Active milestone

Test whether any useful placement survives **uncertain service times**. The [report-preservation study](COVER_RESULTS.md) lost 68 timely reference IDs under a one-pass overrun. A rule protecting branch counts made identical decisions, so the added value of ID checks remains unproved. Keep both as controls. Do not tune on the published queue set.

1. Freeze new repeated-home queues and a service uncertainty set before seeing results. Include nominal work and one extra pass on any one queued job, including on each retry of that job. Choose a fixed action before learning which job or withdrawal occurs. Compare it to farthest next use executing the exact same service vector and event. Cover all integer withdrawal ticks through a justified horizon and include unchanged permissions.
2. Require the reference's timely IDs to survive on every modeled combination. Compare with the same constraint on branch counts, the published nominal-only rule, a simple deadline slack margin, a common decision for both rotations and unrestricted total maximization. Report null opportunities, lost IDs, gains, unchanged costs, work to make a decision and the simplest comparator reproducing it. Test a separately frozen out-of-range perturbation after decisions are fixed.
3. Verify complete masks with independent transitions, then check selected witnesses through 4 MiB scans and SQLite under fixed limits. All arms must share grants, authority, escrow, execution order, event visibility, and recovery. Include failures. Keep this a logical study unless a separate holdout justifies timing trials. If useful choices collapse, record that and reassess whether shielding accepted work at the store is more promising than choosing a worker.

## Last completed milestone

The [report-preservation study](COVER_RESULTS.md) froze [1,024 new queues](evidence/cover/queues.jsonl) and the [plan](research/cover-plan.md) before scoring. The scheduler changed 44 of 2,048 decisions, adding 258 timely IDs with zero losses under nominal conditions. Requiring only per-branch counts admitted the very same alternatives. A hidden extra pass on the first queued job added 301 and lost 68 versus next use. All 144 selected Linux cases completed. [Replay](evidence/cover/replay.json) verified 1,224 authorized releases and 1,130 timely acknowledgments. See [commands and source revisions](evidence/cover/environment.json), [recount](evidence/cover/recount.json) and [249 passing Linux tests](evidence/cover/linux-tests.log).

## Earlier comparisons

The [three-worker experiment](RING_RESULTS.md) froze the [protocol](research/ring-plan.md) before scoring 35,280 pairs. All workers had read another pending input. Best action sets were disjoint in 5,796 pairs, including 4,590 different unique optima. The informed rule gained 6,786 timely reports over the best shared action under modeled timing. On later withdrawals it lost six against that rule and 27,744 against farthest next use. With no change it lost 4,182 against next use. The [156 selected ledgers](evidence/ring/raw.zip) yielded 978 authorized releases, 745 timely. All 24 repairs were late. See [commands and revisions](evidence/ring/environment.json), [recount](evidence/ring/recount.json) and [238 passing Linux tests](evidence/ring/linux-tests.log).

The [eviction experiment](EVICTION_RESULTS.md) completed 12,096 pairs. The best action sets were disjoint in 3,732, with 3,526 unique switches. History earned 856,572 timely reports against 851,158 for the best common decision under the modeled mix. One bit reproduced every selection. Most pending work won by 7,746 when changes came later. The [208 diagnostic ledgers](evidence/eviction/raw.zip) recorded 1,016 releases, 836 timely, including six timely repairs. No unauthorized release was found. See [source revision and commands](evidence/eviction/environment.json), [recount](evidence/eviction/recount.json) and [228 passing Linux tests](evidence/eviction/linux-tests.log).

The [worker-placement study](PLACEMENT_RESULTS.md) evaluated 11,520 three-report queues and 9,240 exploratory four-report queues. The weighted rule matched reload first on every three-report queue. It changed 136 choices in the longer grid, gained 136 credits in its modeled branches and lost 188 on shifted withdrawals. This timing sensitivity and the overlap between warm keys and tracked origins limit the result.

The [80 diagnostic cases](evidence/placement/raw.zip) exercised 4 MiB generations, real report computation and SQLite with synthetic time. Replay verified 432 authorized releases from 520 offers, 311 timely. A clock reference kept old caches alive until cyclic collection. After removing it, all 80 ledgers and traces were identical. The interrupted trace writer is preserved separately. See [commands and source hashes](evidence/placement/environment.json) and [218 passing Linux tests](evidence/placement/linux-tests.log).

The earlier [108-case baseline comparison](BASELINE_RESULTS.md) ran once with no replacements. The independent SQLite check agreed on 670 releases, 310 timely acknowledgments and 305 strict credits. Four of 39 clean repairs earned credit. It remains separate from this logical study.

## Each scheduled run

Inspect Git status, current remote state and recent evidence before editing. Preserve unrelated work; use an isolated worktree when necessary. Select one substantive unfinished milestone and record the exact commands, source revisions, results, limits and next step here. Avoid repeating completed experiments or creating empty commits.

Before every publication commit and push, load the local `github-commit-identity` skill. Both author and committer must be `Abhishekpundir23 <74260202+Abhishekpundir23@users.noreply.github.com>`. Run its pre-commit and HEAD verifiers and inspect every newly authored commit in the push range. Do not add assistant attribution, rewrite existing history, force-push or publish credentials. Verify the remote SHA after pushing.

The relevant unit and integration checks must pass. Label experimental failures separately from passing product checks. Use only defensive, authorized fixtures. Do not contact others, purchase infrastructure or alter host security settings. Report unavailable storage, tools or authentication as a concrete blocker. Continue the hourly schedule until the user pauses or changes it.
