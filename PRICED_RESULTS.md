# Can the report planner afford a route change?

**Keep reactive recovery as the reference.** The new rule, Guard, made four source switches across 100 Linux requests. It recorded five more primary reports on time overall than reactive recovery. All 43 gross gains occurred in requests that used the same initial routes as reactive recovery. The switches themselves gained zero and lost two. Timing variation exceeded the 6% limit, so the observed difference cannot establish an advantage.

The model gave a simpler seven-choice search 53 additional timely reports without losing a primary delivery. That result did not carry over to Linux. Across the [600 comparison cases](evidence/priced/cases.jsonl) the broker delivered all 3,120 reports with a legitimate route and blocked the other 480. These are synthetic customer reports, including repeat observations.

## What the policy checks

A report may use detailed sales or an equivalent certified summary. Every store operation still requires a live customer grant, the underlying DATA grant and the exact source that was read. The [broker](scripts/route_fixture.py) records those reads in fresh logical epochs. A refusal can trigger an independent rebuild on an authorized route. No optimization result grants permission. Losing DATA blocks both routes even when their bytes match.

The new rule, Guard, asks whether switching one report to detailed sales can preserve every customer who would meet their deadline with reactive recovery. It tests each substitution against five possible grant histories and three calibrated price vectors. The reference starts with six summaries and zero selection delay. A switch must retain all those IDs across **every integer nanosecond of planning delay** from zero to the frozen budget. The rule maximizes the sum of each scenario’s minimum gain. It abstains when no safe positive gain exists or when the decision comes back too late. The request clock keeps running even on abstention.

### Why both endpoints can mislead

Consider the [small regression case](tests/test_priced.py) with six reports, a VX withdrawal and a detail substitution for B. The Moore–Hodgson scheduler first handles the jobs it expects to finish on time. It then handles deferred jobs. As planning time increases, a job can be displaced and later return.

| Planning delay in illustrative ticks | Timely reports |
|---|---|
| 0–1 | A, B, D, E, F |
| 2–5 | A, B, C, E, F |
| 6–7 | A, B, C, F |
| 8–10 | A, B, C |
| 11–12 | A, B, E |

Checking only delays 0 and 12 would miss E’s loss at 6. With fixed service durations every comparison on a given schedule is between a deadline and the start time plus a fixed sum of durations. A failed comparison stays false while that path remains active. The [planner](scripts/priced_policy.py) jumps to one tick after the smallest nonnegative slack across successful admission and completion checks, recomputes the path and repeats. Equal times meet the deadline. The [independent implementation](scripts/priced_oracle.py) instead enumerates all subset sums and compares the resulting changes in on-time identities. This checks a delay interval for each fixed price vector. It gives no guarantee between price vectors, on an unmodeled withdrawal or after falling back.

[Cost-aware optimization](https://cs.uwaterloo.ca/~ilyas/papers/MOPT.pdf), [recoverable customer schedules](https://link.springer.com/article/10.1007/s10951-018-0559-z) and [uncertain processing times](https://link.springer.com/article/10.1007/s10479-019-03263-6) have prior work. The narrower question is whether this identity check pays for itself on the report workload. Novelty remains unproven.

## Calibration and logical checks

The [frozen protocol](research/priced-plan.md) separates [40 calibration cases](evidence/priced/pilot.zip) on queues 3 and 4 from the comparison. The [timing samples](evidence/priced/probes.json) include 30 rotations per online rule across the two queues. Calibration used every sample, including outliers. Nearest-rank quartiles for each operation form the [three price vectors](evidence/priced/prices.json). Detail prices are measured separately by size. The 6 MiB median exceeded the 8 MiB median in calibration. We kept the measured values.

| Operation | Calibration median ms | Comparison median ms |
|---|---:|---:|
| Summary build | 32.135 | 35.149 |
| Detailed 4 MiB build | 38.938 | 44.109 |
| Detailed 6 MiB build | 47.151 | 51.601 |
| Detailed 8 MiB build | 46.683 | 58.854 |
| Inspect and commit | 7.981 | 8.029 |
| Inspect and refuse | 0.609 | 0.950 |
| Publish withdrawal | 4.779 | 4.563 |

The selection budget of 261,824 ns is 125% of the probe p90 rounded up. Search time in the logical screen is each rule’s median probe cost, including on abstention. The Linux trials charge elapsed time directly and discard a Guard proposal if selection itself takes longer than budget. All policies dispatch using the same median model once grant changes have arrived. All finish late work.

The [logical screen](evidence/priced/screen.json) reused 128 development queues. The searches may prepare at most one spare. Count maximizes timely deliveries over 448 plans. Preserve additionally protects each timely reactive ID in each primary history. Seven restricts Preserve to six possible single substitutions or none. Guard adds the price and planning-delay checks described above.

| Rule | Changed plans / 128 | Primary timely / 3,840 | Gains / losses vs reactive | Stress timely / 1,792 | Gains / losses vs reactive |
|---|---:|---:|---:|---:|---:|
| Reactive | 0 | 3,468 | 0 / 0 | 1,206 | 0 / 0 |
| Count | 56 | 3,505 | 51 / 14 | 1,173 | 51 / 84 |
| Preserve | 56 | 3,506 | 51 / 13 | 1,173 | 51 / 84 |
| Seven | 53 | 3,521 | 53 / 0 | 1,231 | 36 / 11 |
| Guard | 8 | 3,472 | 5 / 1 | 1,208 | 4 / 2 |

Independent evaluation agreed across 11,520 substitution, price and history combinations, including 64 changes to the timely set inside the interval. The eight selected switches added five primary IDs and lost none versus the zero-delay reference at the scored price. The one primary loss occurred after abstention. Even deciding to do nothing costs time. [Per-queue rows](evidence/priced/screen.jsonl) record the order, timely and authorized bit masks (A is bit zero), preparation ns and finish ns for each outcome.

## Linux service and independent replay

The program ran in an offline Linux container with one CPU quota, 256 MiB and 64 tasks. It retained 28–38 MiB of detail rows for one queue at a time plus certified summaries. The comparison peaked at 61.41 MiB without a memory-limit event. The five snapshots took 1.139 s to prepare and certify. Fresh ledger and grant setup took 40.479 s summed across cases. Both were measured outside the request clock. The measured requests consumed 214.970 s of wall time and 36.258 s of process CPU.

We used prior diagnostic queues 2, 55, 57 and 61 plus control queue 0. These are deliberately selected examples. All six arms received the same grants, one spare slot, serial FIFO order, event visibility and immediate recovery opportunities. Primary cases repeat unchanged and each single source withdrawal three times. Stress covers five further histories once each. The Fixed arm replays earlier witness choices, excluded from the online winner comparison. No arm selected a spare in these cases.

| Rule | Unchanged / 90 | Single loss / 360 | Primary / 450 | Primary gains / losses | Stress / 70 |
|---|---:|---:|---:|---:|---:|
| Reactive | 84 | 275 | 359 | 0 / 0 | 42 |
| Count | 76 | 256 | 332 | 35 / 62 | 41 |
| Preserve | 84 | 247 | 331 | 33 / 61 | 47 |
| Seven | 75 | 255 | 330 | 30 / 59 | 45 |
| Guard | 81 | 283 | 364 | 43 / 38 | 40 |
| Fixed | 78 | 257 | 335 | 38 / 62 | 39 |

The [decision breakdown](evidence/priced/diagnostic.json) shows Guard proposed using detailed rows for customer C on queue 61 in 20 cases. Selection exceeded the budget on 16 of those proposals and 16 other requests that already preferred the baseline. The four executed substitutions included two unchanged histories, one VY loss and one VX plus DATA loss. Timely response differences in requests using identical routes can reflect different dispatch orders and service timing.

The [replay](evidence/priced/replay.json) verified all epochs, read sets, grant updates, store transactions, actual bytes, refusal traces and response deadlines. A [separate recount](evidence/priced/recount.json) independently matched all paired outcomes and timing deviations. The [raw archive](evidence/priced/raw.zip) contains both ledger and caller evidence.

- Of 3,600 offers, 2,363 original reports and 757 fresh retries committed. There were no missing legitimate, duplicate or forbidden effects.
- Of 1,237 refused attempts, 757 subsequently recovered. The 480 terminal refusals comprise 360 lost DATA permissions, 90 reports with neither group route available, and 30 lost customer grants.
- When both summary sources closed, all 180 reports could still reach the store using authorized detailed inputs. When DATA closed, neither route could release a report.

### What varied

The p90 absolute deviation from the three-repeat median was **25.2336% unchanged and 26.3596% after single withdrawals**. Both exceeded the prespecified 6% threshold. Of 174 observations beyond 6%, recorded source reads had the largest absolute stage difference in 117, capture and retirement in 31, and store attempts in 17. These are per-request stage sums compared to the median request in the same group.

A [post hoc transaction breakdown](evidence/priced/transactions.json) split those 117 read-stage differences into 60 led by transaction execution and 57 by commit time. In case 411, the request was 1.325 s slower than its reference, of which 689 ms came from extra read-transaction commit time. The timestamps localize the variation without proving its host or storage cause. No observations were trimmed.

The comparison is inconclusive on speed and fails the no-loss criterion. The interval check concerns a modeled deadline set. Actual permission checks remain independent. This trusted, serial, in-process fixture does not establish containment, concurrent publication safety or production protection against AI attacks. [Groundhog’s earlier integration failures](PRESERVATION_RESULTS.md) remain unresolved. We neither reran it nor substituted a timing model for it.

## Reproduction

[Commands and revisions](evidence/priced/environment.json) record the pinned image and separate phases. The [Linux suite](evidence/priced/linux-tests.log) passed all 389 tests. The [host suite](evidence/priced/host-tests.log) passed 371 and skipped 18 Linux-only tests. To regenerate the decision checks and rescore saved measurement records from the repository root with Python 3.12, run the following.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/priced/SHA256SUMS
python3 -B -m scripts.priced_inputs > "$tmp/cases.jsonl"
python3 -B -m scripts.priced_inputs --pilot > "$tmp/pilot.jsonl"
cmp "$tmp/cases.jsonl" evidence/priced/cases.jsonl
cmp "$tmp/pilot.jsonl" evidence/priced/pilot.jsonl
python3 -B -m zipfile -e evidence/priced/pilot.zip "$tmp/pilot"
python3 -B -m scripts.priced_replay "$tmp/pilot/run-001" > "$tmp/calibration.json"
cmp "$tmp/calibration.json" evidence/priced/calibration.json
python3 -B -m scripts.priced_replay "$tmp/pilot/run-001" --probes evidence/priced/probes.json > "$tmp/prices.json"
cmp "$tmp/prices.json" evidence/priced/prices.json
python3 -B -m zipfile -e evidence/priced/raw.zip "$tmp/live"
python3 -B -m scripts.priced_replay "$tmp/live/run-001" --prices "$tmp/prices.json" --rows "$tmp/rows.jsonl" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/priced/replay.json
cmp "$tmp/rows.jsonl" evidence/priced/rows.jsonl
python3 -B evidence/priced/check.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/priced/recount.json
python3 -B - <<'PY'
import json
from pathlib import Path
base=Path("evidence/priced")
full=json.loads((base/"replay.json").read_text())
other=json.loads((base/"recount.json").read_text())
if other!={k:full[k] for k in ("totals","p90_ppm","changed_p90_ppm")}:
    raise ValueError("recount mismatch")
print("Independent recount matched")
PY
python3 -B -m scripts.priced_screen "$tmp/prices.json" --rows "$tmp/screen.jsonl" > "$tmp/screen.json"
cmp "$tmp/screen.json" evidence/priced/screen.json
cmp "$tmp/screen.jsonl" evidence/priced/screen.jsonl
python3 -B evidence/priced/diagnose.py > "$tmp/diagnostic.json"
cmp "$tmp/diagnostic.json" evidence/priced/diagnostic.json
python3 -B evidence/priced/transactions.py > "$tmp/transactions.json"
cmp "$tmp/transactions.json" evidence/priced/transactions.json
python3 -B -m unittest discover -s tests -p 'test_priced*.py'
```
