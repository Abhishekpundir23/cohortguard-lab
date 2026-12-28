# Which reports should a busy store protect?

28 December 2026 · [Frozen plan](research/drain-plan.md) · [Implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/2ad17ea06ff014547545b2b2d15efb589ff915ed) · [Raw observations](evidence/drain/)

**Protecting named reports kept every eligible deadline commitment and changed the overall on-time count by just 0.014 percentage points.** Across 19,456 simulated bursts, the new rule kept all 66,072 commitments that remained authorized through their deadlines. A rolling Moore–Hodgson scheduler missed 970. Total timely reports were 82,944 versus 82,928 out of 116,736 offers. The difference of 16 depends on the mix of permission changes.

There was a cost. The new rule gained 970 promised reports and 58 others against Moore–Hodgson, but lost 1,012 outside the protected set. It also stored 32 fewer reports overall. In 627 matched bursts the two delivered the same number on time but different reports. The [paired comparison](evidence/drain/comparison.json) counts every offer once per burst and permission history.

## One exchange hidden by a count

In [burst 17](evidence/drain/bursts.jsonl), Y loses permission at tick 1. Worker F had read X. Its report is due at tick 10 and can still be released. E has no auxiliary read and is due at 12. The table shows acknowledgment times for the changed branch. Both schedulers deliver four reports on time.

| Report | Deadline | Honor commitments | Moore–Hodgson |
|---|---:|---:|---:|
| A | 18 | 35 | 35 |
| B | 11 | 10 | 6 |
| C | 23 | 21 | 20 |
| D | 10 | 3 | 3 |
| E | 12 | 24 | **9** |
| F | 10 | **7** | 24 |

In the original earliest-deadline sequence, F would finish at 7 and E at 13. The new rule keeps F. Moore–Hodgson drops the longer F from its preferred set and finishes E early. The [Linux archive](evidence/drain/raw.zip) contains both schedules in `case-059` and `case-058`, respectively. Delaying F is legitimate under a total-count objective. A contract that names F gives a different answer.

## How a commitment works

The [plan and inputs](https://github.com/Abhishekpundir23/cohortguard-lab/commit/65bd6d7732f1580e58252fbc5d89a2e64e1abf29) were committed locally before scoring. Each of 1,024 bursts has six captured reports for separate targets A through F. Two workers have also read X, two Y, and two only their target. Each immutable capture includes every source observed in its epoch. The queue opens after all six workers retire.

1. At tick zero, project the first store attempt of every report in deadline order, including work that will finish late. Mark the IDs that would finish on time.
2. At dispatch, cancel a waiting job if its target has been withdrawn. An original loses its reservation if an auxiliary source is withdrawn. The reservation grants no permission. Only the store can release the bytes.
3. Forecast the remaining queue in deadline order. A known stale original still requires validation, followed by a clean retry. When a prefix is too expensive, set aside its longest optional job and repeat until it fits. A job set aside stays in the actual queue. Dispatch one action and reconsider the entire queue after it finishes.
4. A failed original whose target is still authorized gets one clean retry. The broker reads the target again under a new epoch, recomputes the report and submits a separate capture. The [store](cohortguard/escrow.py) checks all origins of each submitted artifact at commit, even if the grant changed during service. A retry has no inherited reservation.

**Why the promise can hold.** The marked subset starts feasible in deadline order because removing optional jobs only shortens the sequence. The forecast always retains every live marked original. Running its first selected action costs at most the duration charged in that forecast. The rest of the marked subsequence therefore still fits. A new withdrawal can release a reservation or create an optional retry. It cannot add a new mandatory job. If the forecast is empty, no commitment remains. This reasoning assumes exact costs, zero scheduling overhead, one lane, no new arrivals and withdrawals only.

The evaluation denominator is fixed independently of policy. It contains the marked originals whose dependencies stay authorized **through their deadline**, including that tick. No scheduler sees future changes. An authorized release before a later withdrawal earns normal timely credit even if it falls outside this stricter denominator. Unmarked reports and retries can miss deadlines. The policy does not preserve every report that another policy might finish on time.

## Comparison

Each store attempt costs one to four ticks. A retry consumes three setup and load ticks plus one to three passes and another store service. All ten rules share the same nonpreemptive lane, grants, read sets, changes, escrow capacity and recovery opportunities. Late work still runs. The [summary](evidence/drain/summary.json) counts changes to timely sets, strict gains and losses against four reference rules. The archive calls the commitment rule `anchor`, the count baseline `moore` and the retry guard `guard`.

| Rule | Timely | Missed commitments | Late | Withdrawn without release | Timely retries | Retries | Waiting ticks | Busy ticks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Honor commitments | 82,944 | 0 | 25,560 | 8,232 | 10,055 | 34,260 | 899,055 | 535,088 |
| Moore–Hodgson | 82,928 | 970 | 25,608 | 8,200 | 10,076 | 34,214 | 894,866 | 534,813 |
| Protect valid originals | 73,922 | 0 | 33,740 | 9,074 | 4,251 | 34,776 | 1,032,353 | 538,676 |
| Protect all originals | 73,661 | 0 | 34,026 | 9,049 | 3,940 | 34,693 | 1,044,379 | 538,409 |
| Originals first | 71,989 | 0 | 36,019 | 8,728 | 1,712 | 34,052 | 989,953 | 536,103 |
| Shortest action | 68,666 | 9,203 | 40,481 | 7,589 | 3,225 | 32,834 | 849,286 | 530,208 |
| Protect only the first | 64,092 | 10,324 | 43,354 | 9,290 | 5,121 | 35,444 | 1,131,856 | 541,064 |
| FIFO | 60,905 | 14,933 | 47,079 | 8,752 | 3,031 | 34,096 | 989,688 | 536,282 |
| Earliest deadline | 48,065 | 26,349 | 58,870 | 9,801 | 5,780 | 36,105 | 1,217,535 | 543,774 |
| Immediate recovery | 48,065 | 26,349 | 58,870 | 9,801 | 5,780 | 36,105 | 1,217,535 | 543,774 |

Waiting adds time from enqueue to dispatch over attempted services, including retry waits from denial. Busy ticks sum actual modeled work over all bursts. Targets withdrawn before dispatch consume no further service. A withdrawal during an attempt takes effect before the same-tick commit. The store charges the attempt even on denial. The clock excludes planning and initial captures.

- **Simplest preservation rule.** Serving all originals first in deadline order also kept every commitment. Honoring commitments while scheduling recoveries added 11,549 and lost 594 timely reports against that rule.
- **Retry guard.** The [guard](scripts/drain_policy.py) defers a retry if its cost exceeds the smallest remaining slack of any currently valid, timely original in the full pending deadline sequence. The [independent simulator](scripts/drain_oracle.py) compares both sequences explicitly. Checking only the first report missed 10,324 commitments. Protecting even stale originals preserved commitments but gave up 261 timely releases versus checking validity.
- **Two identical controls.** Immediate recovery and global earliest deadline produced identical traces. Each retry inherited the due date and index of the earliest original just attempted. No new arrivals can outrank it here.
- **Count comparison.** The new rule strictly enlarged the Moore–Hodgson timely set in 300 histories and strictly shrank it in 183. The count baseline incurred 4,189 fewer waiting ticks and finished 21 more retries on time. Its static optimality result does not imply an optimal online schedule when permissions change.

### Sensitivity to the mix of changes

| History | Cases | Honor commitments | Moore–Hodgson | Difference | Moore–Hodgson missed commitments |
|---|---:|---:|---:|---:|---:|
| No change | 1,024 | 5,918 | 5,924 | −6 | 97 |
| One auxiliary withdrawal | 4,096 | 19,061 | 19,070 | −9 | 226 |
| Both auxiliaries withdrawn | 2,048 | 7,797 | 7,807 | −10 | 89 |
| Auxiliary then target withdrawn | 12,288 | 50,168 | 50,127 | +41 | 558 |

Only the final group favored the new rule in total timely reports. It accounts for 12 of the 19 equally weighted histories per burst. Excluding that group reverses the difference from +16 to −25. Real event frequencies and service times are unknown.

## Linux checks

All 80 [selected cases](evidence/drain/raw.zip) ran once with no replacements. Each diagnostic used ten rules under unchanged and changed permissions. [Replay](evidence/drain/replay.json) verified 460 authorized SQLite effects from 480 offers, including 331 timely and 129 late. Twenty targets were withdrawn without release. There were 90 denied attempts, 77 retries and 11 timely retries. The new rule kept 33 of 33 commitments in its eight selected cases.

- In burst 0, Y then X were withdrawn. The new rule finished D's retry at its deadline of 20. The retry guard finished it at 43.
- In burst 10, Y then B were withdrawn. The new rule spent ticks 7–10 on B while permission changed. It finished E at 20. The guard finished E exactly at 17.
- Burst 17 shows the F and E exchange above.
- In burst 1, X was withdrawn at 1. The store denied C's original at 7. Its clean retry began immediately, but C itself was withdrawn at 8. The store denied the new capture at 14. C left no stored effect.

One process retained eight real 4 MiB source payloads in a trusted pool, **32 MiB** total. Separate logical worker epochs scanned that pool. There were at most six original artifacts and four clean copies. The container had one CPU, a 256 MiB limit and a 64-task limit. Peak memory was 76,595,200 bytes, peak tasks six and batch CPU usage 91,498,718 microseconds. There were no out-of-memory events. These counters include the full batch. Deadlines use a synthetic clock.

[Read-only replay](scripts/drain_replay.py) reconstructs successful mutations, quotas, report bytes, origins and event order. Denials have no database event. Withdrawals have sequence numbers without timestamps. Exact intervening ticks and refusals depend on the scripted schedule and caller trace. All 80 traces matched the corresponding grid rows. These selected examples do not measure production throughput, native worker isolation or containment. The [earlier Groundhog failures](PRESERVATION_RESULTS.md#groundhog-reproduction) remain unresolved. This study did not rerun Groundhog or assign it a simulated score.

## Prior work and limits

[Moore–Hodgson](https://arxiv.org/abs/2104.06210) minimizes the number of late jobs for a static single machine. [Agnetis et al.](https://doi.org/10.1287/opre.1030.0092) study shared scheduling with a constraint on one group's outcome. [Davis, Tindell and Burns](https://igm.univ-mlv.fr/~masson/pdfANDps/davtinbur93.pdf) study slack for extra work under preemption. [Haritsa, Carey and Livny](https://dsl.cds.iisc.ac.in/publications/conference/rtss90.pdf#page=5) use transaction priorities to decide when validation should wait. [Iskander et al.](https://db.cs.pitt.edu/assets/pdf/2014.tpds.IskanderTWLC14.pdf#page=5) coordinate authorization validation with commit. These are substantial precedents.

The experiment tests whether the scheduler can release specific deadline reservations when captured read sets lose authority while the store independently enforces grants. The combination has a measurable effect on **which** reports finish. Novelty remains open. The [next experiment](NEXT_WORK.md#active-milestone) will test prediction error and the cost of this decision.

## Reproduction

The [environment record](evidence/drain/environment.json) gives source revisions and exact commands. [All 273 Linux tests](evidence/drain/linux-tests.log) passed. The host run skipped 18 platform-specific tests. A fresh Linux repeat matched the host inputs, summary and uncompressed [raw action rows](evidence/drain/rows.jsonl.gz). Each row gives a burst index, a history index in [generator order](scripts/drain_inputs.py) and one trace per rule. Action fields are job index, retry flag, start, finish and disposition. Acknowledgments are in job order.

The first host screen stopped at burst 0, history 1. After the last optional job was removed, the scan checked an empty prefix against an expired deadline and reported an infeasible commitment. The [partial output](evidence/drain/initial-rows.jsonl.gz) contains one unchanged row. A [regression test](tests/test_drain.py) now distinguishes an empty prefix from an infeasible mandatory one. The full screen was rerun from the beginning without changing the plan or inputs.

Run at the checkout root with Python 3.12. The first block of commands verifies the evidence without Docker. The rest regenerates the screen. The remaining 128 reserved bursts have no scores.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/drain/SHA256SUMS
python3 -B -m scripts.drain_inputs > "$tmp/bursts.jsonl"
cmp "$tmp/bursts.jsonl" evidence/drain/bursts.jsonl
python3 -B -m zipfile -e evidence/drain/raw.zip "$tmp"
python3 -B -m scripts.drain_replay "$tmp/run-001" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/drain/replay.json
python3 -B evidence/drain/check_rows.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/drain/recount.json
python3 -B evidence/drain/compare.py > "$tmp/comparison.json"
cmp "$tmp/comparison.json" evidence/drain/comparison.json

python3 -B -m scripts.drain_screen "$tmp/grid"
cmp "$tmp/grid/summary.json" evidence/drain/summary.json
gzip -dc "$tmp/grid/rows.jsonl.gz" > "$tmp/new"
gzip -dc evidence/drain/rows.jsonl.gz > "$tmp/old"
cmp "$tmp/new" "$tmp/old"
python3 -B -m unittest discover -s tests -p 'test_drain.py'
```
