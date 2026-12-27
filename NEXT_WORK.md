# CohortGuard continuation

Updated 27 December 2026. The user authorized ongoing defensive research, implementation, tests, commits and normal pushes to `Abhishekpundir23/cohortguard-lab`. An active local automation resumes the originating chat every eight hours. It requires the device, local execution environment and `/Volumes/MacExtra` workspace to be available; this is not a cloud execution guarantee.

## Current evidence

- Immutable escrow and current-authority release are implemented. The latest completed prototype suite has 140 passing Linux tests; the earlier Docker preservation demonstration passed 18 checks.
- The initial completed 200-case process experiment released all 560 still-authorized reports and no forbidden effects. Its candidate did not consistently beat simple reactive recovery on time. See `PRESERVATION_RESULTS.md`.
- Real Groundhog was tested locally and on native hosted x86. The integration remains unstable; bounded interpreter and FFI diagnostics did not resolve it. Preserve these failures. Do not repeat them without a specific new reason or claim comparative speedups from incomplete runs.
- Novelty is unproven. Ordinary taint, escrow, selective replay, isolation, caching and exhaustive optimization are not claimed as inventions.
- The preregistered larger-state screening is complete: 60/60 cases, 300/300 authorized reports committed, zero forbidden effects, source hashes unchanged. See `STATEFUL_RESULTS.md` and `evidence/stateful-screening/`. The worker retains real source-dependent payloads; cache materialization is charged per epoch. This is an honest synthetic performance fixture, not a containment test or a memory-pressure benchmark.
- Five of six profile/engine groups chose existing policies. The distinct fresh-process 2048 KiB plan reduced late-revocation time but increased unchanged-trace time. A post-hoc threshold (reset before task i > 0 when its calibrated warm task cost exceeds reset cost) reproduces all six candidate cut sets. This undermines attributing the screening result to full optimization; it does not prove general equivalence.
- The completed 648-case holdout provided no evidence of distinctive value for the static optimizer: all six engine/queue plans matched simple measured policies. See `HELDOUT_RESULTS.md`; keep this negative result when proposing the next mechanism.

## Active milestone

Build and validate deterministic deadline accounting for the [temporal report driver](cohortguard/temporal_demo.py). Use the [temporal design](research/temporal-authority-audit.md) to distinguish a completed authorized effect, a cancellation, a genuine missed deadline and a missing acknowledgment. Record every offered recipe with its input generation, arrival, deadline, admission and any rejection. Include rejections in the offered-work denominator. Keep disputed provenance visible separately.

The first fixture should use a fixed scheduler and an injected monotonic clock. Compare required-source revocation just before and just after a deadline, revocation of a collateral source, exact-deadline acknowledgment, a late return, a lost return followed by an idempotent retry, and a rejected but still-authorized report. A later revocation cannot erase an earlier miss. Keep the original commit sequence and timing evidence on retries. Record tie handling and distinguish the logical clock from measured elapsed time. Reconcile the output with the actual effects and temporal audit. Avoid inferring physical commit time from an in-transaction clock sample.

## Later research

- Preregister a separate arrival and wall-clock revocation comparison before collecting performance evidence. Report scheduled and effective permission-change times, setup costs and resources for the entire service. Include simple source-affinity, reactive and deadline policies under the same CPU, memory, concurrency and admission rules. Every policy must receive the same grants, escrow, recovery options and information about events.
- Keep the exact static planner as a bounded reference. Its measured partitions all matched simple baselines. Any new scheduling proposal needs a distinct testable capability, a fresh holdout and a primary-source review. Preserve the Groundhog limitations above.

## Last completed milestone

On 27 December the [temporal experiment](TEMPORAL_RESULTS.md) added fresh version 2 ledgers, ordered mutation records, original sequence IDs for retries, independent read-only replay and interleaved report commits. The measured source is [ab92922](https://github.com/Abhishekpundir23/cohortguard-lab/commit/ab92922978e50595237e4be0bfff38494d6cc3c0). The [Linux suite](evidence/temporal/linux-tests.log) passed 140 tests and [GitHub CI](https://github.com/Abhishekpundir23/cohortguard-lab/actions/runs/52064315566) passed. The suite includes rollback after failures in each mutation type, a subprocess exit before commit, a lost response after commit, a two-writer race and inconsistent history fixtures.

All 720 labeled order checks passed. Each of the 162 early releases was authorized in the pre-fault snapshot and disputed after an injected tracking fault. All 112 exact retries retained their original sequence. Both Linux engines produced the same 42-event trace. In each, one release preceded its grant's revocation and a different release became disputed after fault discovery. Two authorized reports were regenerated from clean state. No availability advantage, novel primitive or real-time deadline performance is established.

Run the commands in [the reproduction guide](TEMPORAL_RESULTS.md#how-to-reproduce) with fresh output directories. See [the environment record](evidence/temporal/environment.json) for the measured source, commands and file hashes, and [the prior-art note](research/temporal-prior-art.md) for relevant precedents. The synthetic order logs, call journals, histories and both streaming ledgers are in the evidence directory. The order check retained the results for each permutation and discarded its temporary databases.

## Each scheduled run

Inspect Git status, current remote state and recent evidence before editing. Preserve unrelated work; use an isolated worktree when necessary. Select one substantive unfinished milestone and record the exact commands, source revisions, results, limits and next step here. Avoid repeating completed experiments or creating empty commits.

Before every publication commit and push, load the local `github-commit-identity` skill. Both author and committer must be `Abhishekpundir23 <74260202+Abhishekpundir23@users.noreply.github.com>`. Run its pre-commit and HEAD verifiers and inspect every newly authored commit in the push range. Do not add assistant attribution, rewrite existing history, force-push or publish credentials. Verify the remote SHA after pushing.

Relevant prototype unit/integration checks must pass. An experimental failure may be committed as clearly labeled evidence; it is not a passing product check. Keep the work defensive and synthetic/authorized. Do not contact others, purchase infrastructure or alter host security settings. Report unavailable storage, tools or authentication as a concrete blocker. Continue the eight-hour schedule until the user pauses or changes it.
