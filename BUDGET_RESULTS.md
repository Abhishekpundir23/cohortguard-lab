# Preserving timely reports when one job runs long

28 December 2026 · [Frozen protocol](research/budget-plan.md) · [Raw decisions and ledgers](evidence/budget/)

**Allowing one extra pass anywhere in the queue prevented the losses seen with nominal estimates, but left very few opportunities to improve.** On 1,024 new six-job queues with two read histories each, the scheduler changed only nine of 2,048 placements. Across seven service profiles and 85 permission scenarios per decision, it gained 387 timely acknowledgments over farthest next use and lost none. That is **0.0032 percentage points** of 12,185,600 offers under synthetic deadlines.

The earlier nominal rule gained 1,215 and lost 211 on this same grid. It delivered more reports on time in aggregate. The new rule protected individual reports at the expense of aggregate completions. Requiring only that the count never fall on any branch admitted the very same alternatives as the ID check. This limits the case for a distinct mechanism.

## A lost deadline caught before dispatch

In the first history of queue 27, workers 0, 1 and 2 have A, B and E warm. They have also read and evicted B, E and A respectively. A report for C is ready, followed by jobs for E, E, E, B, B and A. The reference mixes C into worker 0 because A is needed last. The [nominal rule](COVER_RESULTS.md) prefers worker 1. Both can release C at tick 27.

Suppose C loses permission at 36. Worker 1 has seen C, so it must regenerate the B report in a clean epoch. At nominal cost the retry finishes at 40. If this same B report takes two passes instead of one, the retry finishes at 42. The decision made before dispatch now determines whether three reports meet their deadlines.

| Queue 27 with an extra pass on q3 | q3, B due 41 | q4, B due 42 | q5, A due 45 |
|---|---:|---:|---:|
| Worker 1, nominal choice | 42 | 43 | 46 |
| Worker 0, retained reference | 37 | 38 | 44 |

This is the [first recorded reason](evidence/budget/decisions.jsonl) for rejecting worker 1 on that history. It identifies q3 as the longer job, event 48 as withdrawal of C at tick 36, and bits 7, 8 and 9 as the three lost reports. A report that was already released while authorized remains valid.

There are positive cases too. In the first history of queue 42 with an extra pass on q0 and withdrawal of C at tick 34, placing C on worker 1 instead of worker 0 brings the last A acknowledgment from 47 to 44, inside its deadline of 45. Both examples were selected for explanation. Neither estimates how often such an event occurs.

## The decision rule

The [input file and plan](https://github.com/Abhishekpundir23/cohortguard-lab/commit/c84c429c25a82c1f8ef0c8bfa7f7409223c7fad0) were committed locally before scoring. No queue duplicates the previous study. Preparation matches read counts, ages, charges, pending-source overlap, last access and warm keys across the two [three-worker histories](RING_RESULTS.md). Three warm reports precede C. Six home reports follow in earliest-deadline order. Workers may mix C or restart before C, giving six fixed actions. Only the trusted store authorizes releases. All actions have identical grants, escrow, observed changes and one clean same-slot retry for a collateral refusal.

The [candidate](scripts/budget_policy.py) must keep every ID timely that the reference delivers on time under **the same workload and withdrawal**. That protected set can vary across branches. Each branch combines a service profile with unchanged permissions or one source withdrawn at an integer tick from 25 through 45. Dispatch is at 24 and the last possible deadline is 45. Later withdrawals cannot affect timely sets. They could affect later releases.

The first profile uses the estimated number of passes. Six others add a pass to one particular queued job and its retry if needed. The scheduler knows the set of possibilities, never the actual profile or event. It tries nominal costs first and rejects an action at the first lost reference ID. A single counterexample suffices because the constraint applies to every branch. The reference always remains eligible. If any alternative survives, the scheduler checks all profiles for it. It maximizes total timely reports among survivors and keeps the reference on a tie.

The [comparison](scripts/budget_screen.py) writes all decisions before scoring two additional service profiles. The independent simulator then checks all 10,444,800 timely-ID predictions across the seven modeled profiles, two outside profiles and one tighter deadline control. A [standalone recount](evidence/budget/check_rows.py) reconstructs the admissible sets, decisions, first losses and logical work from recorded outcomes without importing the scheduler.

## Results on the frozen grid

Each ID is counted within its own queue, history, event and profile. The first three numeric columns pool only the seven modeled profiles. The last two give added and lost reports against the same reference when two extra passes occur. The choices stayed fixed.

| Rule | Timely | Added | Lost | Extra on q0 and q5, + / − | Two extra on q3, + / − |
|---|---:|---:|---:|---:|---:|
| Protect IDs on all modeled branches | 8,779,543 | 387 | 0 | 48 / 0 | 43 / 0 |
| Protect counts on each branch | 8,779,543 | 387 | 0 | 48 / 0 | 43 / 0 |
| One ID-preserving action for both histories | 8,779,195 | 39 | 0 | 6 / 0 | 6 / 0 |
| Protect IDs at nominal cost | 8,780,160 | 1,215 | 211 | 165 / 38 | 173 / 63 |
| Nominal plus one tick of slack | 8,779,156 | 0 | 0 | 0 / 0 | 0 / 0 |
| Farthest next use | 8,779,156 | 0 | 0 | 0 / 0 | 0 / 0 |
| Protect most pending work | 8,776,801 | 100,989 | 103,344 | 13,452 / 15,346 | 14,978 / 13,885 |
| Maximize unconstrained total | 8,814,002 | 94,704 | 59,858 | 12,614 / 9,150 | 13,357 / 8,534 |

- **Eligibility was rare.** Both filters admitted the same 22 of 10,240 non-reference alternatives, including ties. The nine changed decisions all reused a worker. None involved a proactive restart. The slack rule compared the timely ID sets twice at nominal cost, first under the original deadlines and then with the deadlines tightened by one tick for both placements. It never changed the reference.
- **No loss on unchanged permissions.** The bounded rule preserved exactly the same timely sets as the reference on unchanged branches. Of its 387 additions across all branches, 66 occurred at nominal cost and 321 with an overrun. The nominal-only filter lost timely IDs in 126 modeled event comparisons with overruns.
- **Outside the assumed range.** Neither frozen two-pass profile produced a loss for the bounded rule. The third diagnostic therefore used the declared fallback, queue 0 with B withdrawn at 34. A [post-hoc extension](evidence/budget/pairs.json) checked all 21 allocations of two extra passes, including both frozen profiles. It found 929 additions and zero losses for the bounded rule, versus 3,473 additions and 1,313 losses for nominal-only. Only placements that differ from the reference require simulation for these paired differences. The result covers the nine changes on this grid. It gives no general two-overrun guarantee.

## How much work can the scheduler skip?

A complete search makes 86,016 forecasts, one per decision, action and modeled profile. Stopping at the first loss used **12,569 forecasts**. The [work totals](evidence/budget/summary.json) include 111,550 nonempty clock intervals, each checked for four possible withdrawals, and 43,777 comparisons of report sets. They exclude the controls and verification. The nominal profile eliminated 10,204 alternatives and settled 2,018 decisions immediately. The first loss came on q0 for eight more alternatives, q1 for four and q3 for two.

### A shortcut found after scoring

All nine changes had a C deadline of 31. An earlier deadline can help prove that every alternative drops a timely report. The [shortcut](scripts/budget_shortcut.py) requires a concrete example for each alternative. If it cannot supply all five, it calls the original decision rule.

1. **Reuse a different worker.** The reference worker has seen two of the three home sources. Both other workers have seen the missing one. Withdraw that source at tick 25. The reference releases C at 27. Both alternatives need a clean retry and finish C at 31. That misses any C deadline from 27 to 30.
2. **Restart any worker.** With unchanged permissions, C finishes at 28 and misses a deadline of 27. For later C deadlines, check the six queued reports. The reference finishes each at 29 plus the cumulative passes through that job. A restart adds at least one tick. From the first use of the reference home onward, it adds at least four ticks because even the last worker in the order of first use would have to reload by then.
3. **Use the remaining slack.** If a queued job is timely with less slack than that delay, the nominal service profile rules out every restart. If slack equals the delay, give that job one extra pass. The reference still meets its deadline and every restart misses it.

The [archive check](evidence/budget/shortcut.json) verified each of 7,210 predicted losses against the independently simulated outcomes. That settled 1,442 of 2,048 decisions, reducing forecasts from 12,569 to 3,917 with identical placements. This argument applies to the specific read histories, reload costs, action set and ID constraint here. A lost ID alone cannot rule out a compensating gain for a count objective. The extra work of the shortcut itself is outside the forecast count. No wall-clock speedup was measured.

## What ran on Linux

The [144 selected cases](evidence/budget/raw.zip) used real 4 MiB source-dependent payloads, three logical caches in one process and a separate SQLite ledger per case. Each family crossed two histories, two service profiles, unchanged and changed permission, and six actions. All completed in one batch with no replacements. The [replay](scripts/budget_replay.py) checked authority and timely results against the ledgers and traces. It found no unauthorized release.

| Diagnostic | Cases | Offered | Stored | Timely | Late | Withdrawn |
|---|---:|---:|---:|---:|---:|---:|
| Gain, queue 42 | 48 | 480 | 480 | 216 | 264 | 0 |
| Avoided loss, queue 27 | 48 | 480 | 480 | 442 | 38 | 0 |
| Fallback, queue 0 | 48 | 480 | 456 | 240 | 216 | 24 |
| **All** | **144** | **1,440** | **1,416** | **898** | **518** | **24** |

Only two of [18 successful retries](evidence/budget/replay.json) met their deadlines. The single-CPU container had a 256 MiB memory limit and a 64-task limit. The counters in `run-001/resources.json` record 62,017,536 bytes peak memory, six peak tasks, 218,425,605 microseconds of CPU consumed across the batch and zero out-of-memory events.

The deadlines and permission clocks are synthetic. These selected examples exercise the trusted store and report computation. They cannot establish isolation, an expected production gain or the latency of the scheduler. The earlier Groundhog integration remains unresolved. It was not rerun or assigned a simulated score.

## Relation to existing work

[Goldberg and Shabtay, §2.1 and Remark 1](https://arxiv.org/html/2602.02748v2) study processing times with a bounded number of deviations. They distinguish jobs guaranteed timely across all realizations from an objective based on the worst total number of late jobs. Here the protected set is the reference's timely reports on **each matched realization**. It can change from one realization to the next.

[Mutapcic and Boyd, §5.1](https://stanford.edu/~boyd/papers/pdf/prac_robust.pdf#page=10) use violating scenarios to refine a robust optimization problem and discuss the limits of approximate checks. Here a single verified loss discards one of six fixed actions. Every surviving alternative is evaluated on every modeled scenario. These precedents and the matching count baseline leave novelty unproven.

The small number of changes makes another worker-placement variant a low priority. The [next experiment](NEXT_WORK.md#active-milestone) asks whether a busy store can protect completed work when recoveries compete for service.

## Reproduce and inspect

The [environment record](evidence/budget/environment.json) includes the exact revisions, container template, commands and decision digest taken before scoring. The [implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/23a2e9085dd9b937e39d98a0d04f994f205dc727) passed [261 Linux tests](evidence/budget/linux-tests.log). The host suite had 18 platform skips. The Linux repeat matched host queue, decision and summary files and the decompressed grid and two-pass rows byte for byte.

In [decisions.jsonl](evidence/budget/decisions.jsonl), rejection triples contain the profile, event index and missing report mask. Index zero means no withdrawal. Subsequent indices advance in A, B, E, C order for each tick from 25 through 45. Bits 0–2 are warmups, bit 3 is C, and bits 4–9 represent q0 through q5. The [full rows](evidence/budget/rows.jsonl.gz) contain all simulated sets, including rejected actions. Compare the [independent recount](evidence/budget/recount.json) with the [scorer](evidence/budget/summary.json).

Run from the repository root with Python 3.12 and a fresh temporary directory. The first part checks the archive without Docker. The second regenerates the placements and scores. Gzip headers can vary, so compare the decompressed rows.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/budget/SHA256SUMS
python3 -B -m scripts.budget_queues > "$tmp/queues.jsonl"
cmp "$tmp/queues.jsonl" evidence/budget/queues.jsonl
python3 -B -m zipfile -e evidence/budget/raw.zip "$tmp"
python3 -B -m scripts.budget_replay "$tmp/run-001" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/budget/replay.json
python3 -B evidence/budget/check_rows.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/budget/recount.json
python3 -B -m scripts.budget_shortcut evidence/budget/rows.jsonl.gz > "$tmp/shortcut.json"
cmp "$tmp/shortcut.json" evidence/budget/shortcut.json

python3 -B -m scripts.budget_screen freeze "$tmp/grid"
cmp "$tmp/grid/decisions.jsonl" evidence/budget/decisions.jsonl
python3 -B -m scripts.budget_screen score "$tmp/grid"
cmp "$tmp/grid/summary.json" evidence/budget/summary.json
python3 -B -m scripts.budget_pairs "$tmp/grid/decisions.jsonl" "$tmp/pairs"
cmp "$tmp/pairs/pairs.json" evidence/budget/pairs.json
for file in grid/rows.jsonl.gz pairs/pairs.jsonl.gz
do
 gzip -dc "$tmp/$file" > "$tmp/new"
 gzip -dc "evidence/budget/$(basename "$file")" > "$tmp/old"
 cmp "$tmp/new" "$tmp/old"
done
python3 -B -m unittest discover -s tests -p 'test_budget.py'
```
