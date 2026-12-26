# CohortGuard continuation

Updated 26 December 2026. The user authorized ongoing defensive research, implementation, tests, commits and normal pushes to `Abhishekpundir23/cohortguard-lab`. An active local automation resumes the originating chat every eight hours. It requires the device, local execution environment and `/Volumes/MacExtra` workspace to be available; this is not a cloud execution guarantee.

## Current evidence

- Immutable escrow and current-authority release are implemented. The latest completed prototype suite has 105 passing Linux tests; the earlier Docker preservation demonstration passed 18 checks.
- The initial completed 200-case process experiment released all 560 still-authorized reports and no forbidden effects. Its candidate did not consistently beat simple reactive recovery on time. See `PRESERVATION_RESULTS.md`.
- Real Groundhog was tested locally and on native hosted x86. The integration remains unstable; bounded interpreter and FFI diagnostics did not resolve it. Preserve these failures. Do not repeat them without a specific new reason or claim comparative speedups from incomplete runs.
- Novelty is unproven. Ordinary taint, escrow, selective replay, isolation, caching and exhaustive optimization are not claimed as inventions.
- The preregistered larger-state screening is complete: 60/60 cases, 300/300 authorized reports committed, zero forbidden effects, source hashes unchanged. See `STATEFUL_RESULTS.md` and `evidence/stateful-screening/`. The worker retains real source-dependent payloads; cache materialization is charged per epoch. This is an honest synthetic performance fixture, not a containment test or a memory-pressure benchmark.
- Five of six profile/engine groups chose existing policies. The distinct fresh-process 2048 KiB plan reduced late-revocation time but increased unchanged-trace time. A post-hoc threshold (reset before task i > 0 when its calibrated warm task cost exceeds reset cost) reproduces all six candidate cut sets. This undermines attributing the screening result to full optimization; it does not prove general equivalence.
- The completed 648-case holdout provided no evidence of distinctive value for the static optimizer: all six engine/queue plans matched simple measured policies. See `HELDOUT_RESULTS.md`; keep this negative result when proposing the next mechanism.

## Active milestone

Implement the smallest ordered authority-history extension and independent temporal auditor described in `research/temporal-authority-audit.md`, using fresh explicitly versioned experimental ledgers. First establish correct historical authorization; do not add an optimizer or claim deadline improvement in the same step. Preserve existing schemas and evidence without silent migration. Every relevant mutation and its history record must share one transaction, including registration, reads, capture, revocation, epoch changes, faults and new effects. Cover or explicitly disable paths that bypass the history-aware controller.

The independent auditor must distinguish an authorized effect committed before later revocation from a forbidden later effect, return the original sequence for exact retries without recharge, and flag historically disputed provenance after a late epoch fault. Test rollback/crash windows, competing commit/revoke calls, mismatched history and old-generation retries. Use deterministic logical events first. A separate clock sample inside a transaction cannot prove durable completion before a real deadline or expiry. The design specifies commit-acknowledgment and offered-work accounting for a later timing experiment.

Do not repeat the completed static holdout or tune the same six-task objective just to seek a win. All candidate plans matched existing measured policies. Retain the exact planner as a bounded reference, and require a distinct testable capability and comparison against simple source-affinity/resource-aware alternatives before renewing an invention claim.

## After temporal-audit correctness

1. Define deadline and admission semantics under a stated, equal total resource budget before implementing them. The current driver holds all commits behind a batch barrier. Its final-state authorization audit is valid for that protocol. Streaming commits or wall-clock revocations require an authority-history audit at each commit's linearization point; a final revoked flag would incorrectly classify earlier authorized effects. Keep failures, canceled work and missed legitimate completions distinct.
2. Include controller and reset-manager resources before making whole-system memory or efficiency claims. Worker RSS and retained payload bytes alone are insufficient.
3. Investigate whether a distinctly useful mechanism survives strong warm-reset, source-affinity and reactive baselines. Check primary prior art against the exact mechanism. Retain null findings and abandon weak novelty claims.
4. Revisit Groundhog only with a concrete compatibility hypothesis or a feasible faithful original environment. Do not weaken isolation, omit failed runs, or silently replace it with modeled reset costs.

## Last completed milestone

The fixed heldout comparison completed on 26 December 2026: 648/648 cases, 2592/2592 authorized reports committed, 1296 canceled tasks and zero forbidden effects. The independent audit checked all ledgers, 4005 captured artifacts, journals, quota/effect bindings, source hashes and 540 paired ratios. All 121 Linux tests and source CI passed. No case was rerun or dropped. Whole-driver time was 1138.22 seconds; observed whole-container peak memory was 91.61 MiB under the 256 MiB cap, with no memory-limit/OOM events. This is not a memory-pressure or arbitrary-compromise test.

The protocol was preregistered in `19cb32c5ddb2e5d63bcb57e2b595190ac0ec83ae`; measured source is `88d62699944a7e35fbdef1d3fcf15e355b0f4bdb`. Run command: `python -B -m cohortguard.heldout_bench --output /out/run-001`, inside the pinned Linux image with resource/security settings recorded in `evidence/heldout-reset/environment.json`. Full results, raw ledgers/logs, source manifests, audit script/result and per-event tables are retained in `evidence/heldout-reset/` and interpreted in `HELDOUT_RESULTS.md`. The local original is `/Volumes/MacExtra/2026-12-25/hey/work/heldout-reset/run-001`.

Every candidate cut set matched at least one existing policy. Four groups matched threshold; the two clustered groups matched source-boundary and fixed-pair policies. Clustered improvements over threshold therefore do not establish a benefit from exact optimization. Candidate was slower than reactive recovery in all 18 unchanged-permission paired observations. Primary-source research in `research/heldout-prior-art.md` strengthens the novelty limits. The next-step design is unimplemented; no deadline or streaming claim is supported yet. Groundhog diagnostics were not repeated.

## Each scheduled run

Inspect Git status, current remote state and recent evidence before editing. Preserve unrelated work; use an isolated worktree when necessary. Select one substantive unfinished milestone and record the exact commands, source revisions, results, limits and next step here. Avoid repeating completed experiments or creating empty commits.

Before every publication commit and push, load the local `github-commit-identity` skill. Both author and committer must be `Abhishekpundir23 <74260202+Abhishekpundir23@users.noreply.github.com>`. Run its pre-commit and HEAD verifiers and inspect every newly authored commit in the push range. Do not add assistant attribution, rewrite existing history, force-push or publish credentials. Verify the remote SHA after pushing.

Relevant prototype unit/integration checks must pass. An experimental failure may be committed as clearly labeled evidence; it is not a passing product check. Keep the work defensive and synthetic/authorized. Do not contact others, purchase infrastructure or alter host security settings. Report unavailable storage, tools or authentication as a concrete blocker. Continue the eight-hour schedule until the user pauses or changes it.
