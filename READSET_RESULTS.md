# Can one observation protect three report inputs?

**Keep the atomic path opt-in.** It reduced read transactions by two thirds and preserved every authorized release on these synthetic queues. It delivered 507 of 576 primary reports on time, compared with 366 for the existing path. But 12 individual reports that met their deadlines in the serial arm missed them in the atomic arm. Timing variation exceeded the 6% limit in all four primary measurements. This trial does not establish a reliable speed advantage.

## What changed

The [trusted broker](scripts/readset_fixture.py) prepares six customer reports from certified partition totals. Each report needs its own customer grant, DATA, and its actual source, such as VX. If VX is withdrawn, the original remains in private escrow. After a refusal the broker can rebuild from detailed rows on DX in a fresh worker epoch if all necessary grants remain live. Losing the customer grant or DATA blocks that route too. The report store checks every recorded origin when committing the output.

The serial path records each origin in a separate transaction. The opt-in [atomic path](cohortguard/readset.py) derives the three required origins from the recipe. It takes the SQLite writer, samples the clock once, and checks the entire set before writing. It appends three ordered audit records and adds each origin to the worker’s cumulative exposure set. A failed grant check writes nothing. An exception during any append rolls the whole transaction back. Earlier exposures and unknown-input flags survive. The existing escrow and release logic is unchanged.

An observation records **possible exposure**. The broker must bind the right customer, group and route and withhold all report input until the call succeeds. The clock sample governs this check only. A later withdrawal can still arrive before computation, capture or release. This prototype neither isolates a worker nor stops an in-progress read. It relies on a trusted caller to choose and record the actual inputs.

[Iskander et al.](https://people.cs.pitt.edu/~adamlee/pubs/2011/iskander2011spcc.pdf#page=4) distinguish a consistent policy view from freshness. [Muniswamy-Reddy et al.](https://www.seltzer.com/assets/publications/Making-a-Cloud-Provenance-Aware.pdf#page=4) study atomic data and provenance storage. [SQLite writer isolation](https://www.sqlite.org/isolation.html) supplies the serialization used here. Batching has established precedents. This trial tests an engineering hypothesis and leaves the novelty question open.

## When a withdrawal overlaps observation

The [30 separate host cases](evidence/readset/boundaries.zip) used a 1 MiB source for customer A. A second connection withdrew A, DATA or VX before observation, at either interior position, after observation or after private capture. For the interior probes the second connection first inspected the ledger and tried to start a write with zero wait. In all six atomic probes it saw no uncommitted reads or exposures and received [SQLITE_BUSY](https://www.sqlite.org/lang_transaction.html). The withdrawal then committed immediately after observation, before computation. A serial withdrawal at the same position committed between reads.

| [Checked result](evidence/readset/boundary-results.json) | Serial | Atomic |
|---|---:|---:|
| Declarations refused | 6 | 3 |
| Refusals leaving a partial record | 5 | 0 |
| Recorded origins | 35 | 36 |
| Private captures | 9 | 12 |
| Store refusals | 9 | 12 |
| Reports released | 0 | 0 |

For example, withdrawing VX after the first recorded origin lets the serial arm record DATA and then refuse VX. The atomic arm completes all three checks before the withdrawal can commit. Its caller still computes the report and saves a private copy. The store refuses release. Across the interior probes, this difference accounts for all three extra private captures. These histories differ in when the withdrawal takes effect, so they are excluded from timing comparisons. The probes test visibility and event order. They do not measure writer wait times.

## Paired Linux experiment

The [protocol](research/readset-plan.md) and [256 requests](evidence/readset/cases.jsonl) were frozen before measurement. Each pair shares one of four development queues, deadlines, grant changes, FIFO admission, fixed earliest-deadline dispatch, retry rules and initial summary routes. No arm has a spare or an online planner. Withdrawals occur after the six captures and before dispatch. Both arms finish all late work. Six repetitions per primary history alternate which arm runs first. Four stress histories have two repetitions each. The 128 reserved queues remain unused.

The request clock runs from immediately before choosing the fixed plan through the final reply. One read interval spans all three origins on both paths. A timely credit requires the store’s successful reply by that customer’s deadline. [Replay](scripts/readset_replay.py) checks every ledger, report payload, refusal, worker epoch, FIFO interval and clock sample against the frozen case. It compares paired event sequences after removing clock fields, effect bytes and caller attempts. [A separate recount](evidence/readset/check.py) uses replies and stored effects from the [raw archive](evidence/readset/raw.zip).

### Where the gains and losses occurred

| Grant changes | Authorized per arm | Serial on time | Atomic on time | Gained | Lost |
|---|---:|---:|---:|---:|---:|
| None | 144 | 128 | 132 | 10 | 6 |
| VX | 144 | 118 | 133 | 21 | 6 |
| VY | 144 | 86 | 133 | 47 | 0 |
| VX and VY | 144 | 34 | 109 | 75 | 0 |
| **Primary total** | **576** | **366** | **507** | **153** | **12** |
| Separate stress histories | 64 | 57 | 64 | 7 | 0 |

These counts include repeats. Gains and losses compare the same customer within a matched queue and block. Stress covers VX with A, VX with DX, DATA alone and VX with DATA. Per arm, 334 originals and 306 clean retries reached the store. Of 434 refused originals, the other 128 had no legal route. All 640 authorized reports per arm were stored exactly once. No forbidden effect appeared. All 128 pairs had identical logical histories and report bytes.

[Exploratory repeat analysis](evidence/readset/repeats.json) groups the 576 primary offers into 96 distinct combinations of queue, history and customer. Only **seven** gained in all six repeats, six of them under loss of both summary grants. Six combinations gained in some repeats and lost in others. A single arm’s own deadline status varied across repeats for 36 of 96 combinations in serial mode and 44 of 96 in atomic mode. A gain in a single pair is weak evidence of a reliable improvement.

### What the timers measured

| Primary group | Paired median reduction in read time | Paired median reduction in wall time | Serial p90 variation | Atomic p90 variation |
|---|---:|---:|---:|---:|
| Unchanged | 65.90% | 26.06% | 42.63% | 44.57% |
| Changed | 66.43% | 25.04% | 17.55% | 13.35% |

[Full replay](evidence/readset/replay.json) and [independent recount](evidence/readset/recount.json) agreed. Each reduction is the median of paired differences divided by the serial time for that pair. Variation is the nearest-rank p90 of absolute deviations from the six-repeat median, divided by that median, within each queue, history and arm. The observed median reductions exceeded the 15% read and 5% request thresholds. The repeatability and no-loss requirements failed. All observations were retained.

**The two losses affected entire six-report requests.** In queue 2 with VX withdrawn, case 065 took 17.498 s against 0.354 s in case 064. Without a withdrawal, case 089 took 7.211 s against 0.217 s in case 088. The two atomic requests spent 17.327 s and 7.081 s inside SQLite commit calls. A serial request also took 16.326 s in case 000. Across the whole trial, atomic requests used **more total wall time** despite the lower paired median. The clocks locate the delay but cannot establish its cause.

Of 37 primary requests outside the 6% band, the largest stage difference occurred during capture and retirement in 16, observation in 15, a store attempt in five and worker start in one. Within those stages, [28 differences were led by commit time and nine by execution](evidence/readset/transactions.json). Each reference uses the average of the two middle requests by wall duration. Fields prefixed with `twice_` retain exact half-nanosecond differences by storing twice the signed difference. A stage can offset a difference elsewhere.

### Resources and scope

| All 128 requests per arm | Serial | Atomic |
|---|---:|---:|
| Read transactions | 3,222 | 1,074 |
| Recorded origins | 3,222 | 3,222 |
| All instrumented transactions including grants | 10,152 | 8,004 |
| Final ledger bytes | 13,729,792 | 13,729,792 |
| Request CPU seconds | 6.356 | 5.503 |
| Request wall seconds | 59.464 | 61.855 |
| Setup and grant seconds outside request clock | 11.455 | 18.584 |

One offline Linux container ran the batch with a one-CPU quota, 256 MiB and a 64-task limit. One queue at a time retained 28–38 MiB of detail bytes plus certified summaries. Four pools took 0.811 s to construct and verify outside service. Cgroup memory peaked at 68.53 MiB and tasks peaked at six, with no memory-limit event. Each database used the output bind mount with unchanged SQLite durability settings. The [per-case rows](evidence/readset/rows.jsonl) include nanosecond timings and bit masks with customer A at bit zero.

These are synchronous, source-dependent computations with logical worker epochs. They do not establish concurrent read cancellation, process containment, crash recovery, deployment readiness or protection against AI-driven attacks. Groundhog’s earlier integration failures remain unresolved. No comparison with its failed runs was made. The next question is whether a matching pending withdrawal can stop the input handoff and still allow a clean alternative report.

The [Linux suite](evidence/readset/linux-tests.log) passed all 403 tests. The [host suite](evidence/readset/host-tests.log) reported 403 tests with 18 skips and no failures. The [new tests](tests/test_readset.py) include interrupted writes, existing exposure retention, exact expiry, stale epochs, missing inputs and altered evidence.

## Reproduction

The [environment file](evidence/readset/environment.json) records the [plan commit](https://github.com/Abhishekpundir23/cohortguard-lab/commit/acaab573dac878b59736c75c09f2766194ada3e8), [implementation commit](https://github.com/Abhishekpundir23/cohortguard-lab/commit/8486b4e67cdcebca79d8c0fcc93a9eba0db02bf5), image, resource limits, fresh measurement commands and suite commands. Run the following from the repository root with Python 3.12 to verify the archived observations. New runs will have different clocks.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/readset/SHA256SUMS
python3 -B -m scripts.readset_inputs > "$tmp/cases.jsonl"
python3 -B -m scripts.readset_inputs --boundaries > "$tmp/boundaries.jsonl"
cmp "$tmp/cases.jsonl" evidence/readset/cases.jsonl
cmp "$tmp/boundaries.jsonl" evidence/readset/boundaries.jsonl
python3 -B -m zipfile -e evidence/readset/boundaries.zip "$tmp"
python3 -B -m zipfile -e evidence/readset/raw.zip "$tmp"
python3 -B -m scripts.readset_boundaries "$tmp/boundaries" > "$tmp/boundary-results.json"
cmp "$tmp/boundary-results.json" evidence/readset/boundary-results.json
python3 -B -m scripts.readset_replay "$tmp/run-001" --rows "$tmp/rows.jsonl" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/readset/replay.json
cmp "$tmp/rows.jsonl" evidence/readset/rows.jsonl
python3 -B evidence/readset/check.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/readset/recount.json
python3 -B - <<'PY'
import json
from pathlib import Path
base=Path("evidence/readset")
full=json.loads((base/"replay.json").read_text())
other=json.loads((base/"recount.json").read_text())
if other!={k:full[k] for k in ("totals","variation_ppm","improvement_ppm")}:
    raise ValueError("recount mismatch")
print("Independent recount matched")
PY
python3 -B evidence/readset/transactions.py > "$tmp/transactions.json"
cmp "$tmp/transactions.json" evidence/readset/transactions.json
python3 -B evidence/readset/repeats.py > "$tmp/repeats.json"
cmp "$tmp/repeats.json" evidence/readset/repeats.json
python3 -B -m unittest discover -s tests -p 'test_readset*.py'
```
