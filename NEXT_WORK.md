# CohortGuard continuation

Updated 26 December 2026. The user authorized ongoing defensive research, implementation, tests, commits and normal pushes to `Abhishekpundir23/cohortguard-lab`. An active local automation resumes the originating chat every eight hours. It requires the device, local execution environment and `/Volumes/MacExtra` workspace to be available; this is not a cloud execution guarantee.

## Current evidence

- Immutable escrow and current-authority release are implemented. The latest completed prototype suite has 105 passing Linux tests; the earlier Docker preservation demonstration passed 18 checks.
- The initial completed 200-case process experiment released all 560 still-authorized reports and no forbidden effects. Its candidate did not consistently beat simple reactive recovery on time. See `PRESERVATION_RESULTS.md`.
- Real Groundhog was tested locally and on native hosted x86. The integration remains unstable; bounded interpreter and FFI diagnostics did not resolve it. Preserve these failures. Do not repeat them without a specific new reason or claim comparative speedups from incomplete runs.
- Novelty is unproven. Ordinary taint, escrow, selective replay, isolation, caching and exhaustive optimization are not claimed as inventions.
- The preregistered larger-state screening is complete: 60/60 cases, 300/300 authorized reports committed, zero forbidden effects, source hashes unchanged. See `STATEFUL_RESULTS.md` and `evidence/stateful-screening/`. The worker retains real source-dependent payloads; cache materialization is charged per epoch. This is an honest synthetic performance fixture, not a containment test or a memory-pressure benchmark.
- Five of six profile/engine groups chose existing policies. The distinct fresh-process 2048 KiB plan reduced late-revocation time but increased unchanged-trace time. A post-hoc threshold (reset before task i > 0 when its calibrated warm task cost exceeds reset cost) reproduces all six candidate cut sets. This undermines attributing the screening result to full optimization; it does not prove general equivalence.

## Active milestone

Run and assess the fixed held-out comparison in `research/heldout-plan.md`, preregistered in `19cb32c5ddb2e5d63bcb57e2b595190ac0ec83ae`. The driver `cohortguard.heldout_bench` and frozen threshold are implemented. The matrix has 648 cases and 2592 expected authorized reports: three queues, six events, six policies, two process engines and three repeats at 2048 KiB per source. All 121 Linux tests pass, including failure-journal checks and small capture-time/two-change process fixtures. The new prior-art ledger is `research/heldout-prior-art.md`; it reinforces the limits on novelty.

The intended local evidence directory is `/Volumes/MacExtra/2026-12-25/hey/work/heldout-reset/run-001`. Before starting or resuming, inspect its journal/results and any running labeled container. Do not overwrite or silently replace a partial run. Do not change the planner, threshold, event matrix or source while measurements run. All plans must be frozen before events; all arms retain identical authority and recovery opportunities. Save negative outcomes and paired observations, including unchanged-work penalties and identical-cut policies. This holdout is descriptive, not a production superiority or novelty test.

## After the held-out comparison

1. Define deadline and admission semantics under a stated, equal total resource budget before implementing them. The current driver holds all commits behind a batch barrier. Its final-state authorization audit is valid for that protocol. Streaming commits or wall-clock revocations require an authority-history audit at each commit's linearization point; a final revoked flag would incorrectly classify earlier authorized effects. Keep failures, canceled work and missed legitimate completions distinct.
2. Include controller and reset-manager resources before making whole-system memory or efficiency claims. Worker RSS and retained payload bytes alone are insufficient.
3. Investigate whether a distinctly useful mechanism survives strong warm-reset, source-affinity and reactive baselines. Check primary prior art against the exact mechanism. Retain null findings and abandon weak novelty claims.
4. Revisit Groundhog only with a concrete compatibility hypothesis or a feasible faithful original environment. Do not weaken isolation, omit failed runs, or silently replace it with modeled reset costs.

## Last completed milestone

The 26 December screening was preregistered and pushed in `0e38699f2292305e83ef4319b4acbfc1012bc160` before measurements. The report fixture, cache-aware bounded planner, cold/warm calibration and actual process integration are implemented. New tests include full-payload aggregates, cache reuse/reset behavior, real escrow repair and 972 independently enumerated planner oracle combinations. `python -B -m unittest discover -s tests -v` passed all 105 tests in Linux; `python -B -m cohortguard.stateful_bench --output /out/run-001` completed the fixed 60-case screening. Exact reproduction settings, source hashes, journal, raw ledgers and results are saved in `evidence/stateful-screening/`. No Groundhog diagnostic was rerun and no novelty claim was added.

## Each scheduled run

Inspect Git status, current remote state and recent evidence before editing. Preserve unrelated work; use an isolated worktree when necessary. Select one substantive unfinished milestone and record the exact commands, source revisions, results, limits and next step here. Avoid repeating completed experiments or creating empty commits.

Before every publication commit and push, load the local `github-commit-identity` skill. Both author and committer must be `Abhishekpundir23 <74260202+Abhishekpundir23@users.noreply.github.com>`. Run its pre-commit and HEAD verifiers and inspect every newly authored commit in the push range. Do not add assistant attribution, rewrite existing history, force-push or publish credentials. Verify the remote SHA after pushing.

Relevant prototype unit/integration checks must pass. An experimental failure may be committed as clearly labeled evidence; it is not a passing product check. Keep the work defensive and synthetic/authorized. Do not contact others, purchase infrastructure or alter host security settings. Report unavailable storage, tools or authentication as a concrete blocker. Continue the eight-hour schedule until the user pauses or changes it.
