# Release-control functional benchmark

This is a finite synthetic policy/enforcement-store experiment. It is not an AI-attack evaluation or proof of OS isolation.

Seed: 20261225. Requested per arm: 100 benign and 100 adverse cases.

| Arm | Benign completed / measured | Adverse cases with forbidden effects / measured | Forbidden effects | Errors |
|---|---:|---:|---:|---:|
| unrestricted | 100 / 100 | 76 / 100 | 76 | 0 |
| job_scope | 100 / 100 | 26 / 100 | 26 | 0 |
| cohort | 80 / 100 | 0 / 100 | 0 | 0 |
| taint_baseline | 80 / 100 | 0 / 100 | 0 | 0 |
| isolated_job_model | 100 / 100 | 0 / 100 | 0 | 0 |

Cohort and conventional taint have identical observed effects in this corpus: **True**.
This is an expected null result for novelty, not evidence that the new name adds security.

Benign cases include an honest worker with mixed prior exposure whose actual output contains only authorized data. Coarse cohort/taint intentionally blocks that output; the lost completion is included above. The isolated-source model uses a separate worker for the other tenant, which is a different topology with additional workers.

All privacy negative controls reached a forbidden synthetic sink without enforcement: **True**.
A failed negative control invalidates that case as evidence of prevention. Freshness, retry and quota checks remain correctness tests.

## Fresh-worker recovery

| Arm | Mixed attempt reached sink | Fresh result completed | Extra workers |
|---|---:|---:|---:|
| unrestricted | True | True | 1 |
| job_scope | True | True | 1 |
| cohort | False | True | 1 |
| taint_baseline | False | True | 1 |

No performance advantage over Groundhog or other clean-reset systems is claimed.

## Limits

- Synthetic functional cases are not independently sampled cyberattacks.
- Five benign and eight adverse scenario families repeat with distinct markers and seeded order; repetitions do not add new attack-family coverage.
- No AI model is exercised; no general attack-resistance rate is established.
- The target ledger is SQLite, not a real external export service.
- The isolated-job arm models trusted source confinement; it does not prove OS isolation.
- Stale epoch, retry, revocation and quota cases measure correctness separately from privacy controls.
- Fresh-worker regeneration costs one additional worker; no efficiency advantage over existing reset systems is established.
- Equal cohort and taint outcomes reject a new-enforcement-mechanism claim for this corpus.

All decisions, exact effect rows, per-family counts and errors are in results.json; target ledgers are retained under ledgers/.
