# Preserving report deadlines when service takes longer than expected

28 December 2026 · [Frozen protocol](research/margin-plan.md) · [Raw orders and ledgers](evidence/margin/)

**Reserving only the time available at each promised deadline reduced missed commitments from 40,576 to 31,598.** The comparison covers 858,936 commitments across 13 profiles that charged for scheduling. The reduction is 8,978 misses, or 22.1% relative to the [earlier scheduler](DRAIN_RESULTS.md) with the fallback described below. Every policy faced the same deadlines, grants and hidden cost profiles.

Much of the gain came from accounting for dispatch cost and handling overload. That control missed 33,027 commitments. The additional reserve saved 1,429 additional commitments but finished 2,754 fewer total reports on time than the control. The choice depends on whether particular reports have been promised.

## How many deadlines could any schedule meet?

Start with the six originals in earliest-deadline order. Mark each report that would finish on time at the original uncharged cost, counting the service of late jobs too. Score the marked IDs whose **entire original read set** remains authorized through their deadline. The original list and the permission history determine this denominator before any comparison. A timely release before a later withdrawal can still count in the general total. The scheduler never sees the future grant filter.

For a lower bound on misses, give an offline scheduler every future change and actual cost. All scored originals are ready at the beginning and can still commit at their deadline. No retry is needed for these originals. Any feasible subset can run first in deadline order, since swapping adjacent deadline inversions cannot hurt feasibility. Delaying all other work until afterwards is allowed. The [reference](scripts/margin_oracle.py) enumerates feasible subsets. A [separate calculation](evidence/margin/check_rows.py) tracks the earliest finish for each possible number of timely reports.

- **11,394** commitments would miss even if dispatched first.
- **11,068** additional misses were unavoidable because the original commitments could not all fit together. This count does not identify which reports must lose.
- **9,136** of the new scheduler's misses were above that joint minimum of **22,462**. A scheduler operating online may lack the information needed to recover them.

## The experiment

Use the first 1,024 [bursts](evidence/drain/bursts.jsonl) and all 19 permission histories from the previous study. Each burst has six reports A–F. Two workers also read X, two also read Y, and two read only their own target. All six original artifacts are in immutable escrow before service starts. Only the trusted store can release them.

The baseline clock is divided into quarters. Planning takes one quarter before every dispatch in a charged profile. The broker publishes any intervening changes and cancels pending targets whose own grants have been withdrawn. A stale original still pays validation. A collateral refusal permits one clean attempt in a fresh epoch. A withdrawal precedes a read or commit at the same time. The single service lane never overlaps release and regeneration.

The [input order](scripts/margin_inputs.py) includes one uncharged control, one charged control, six profiles adding one tick to a particular original store service and six adding one tick to a particular recovery before recapture. If a delayed action is never attempted, there is no extra charge. The policies know whether they have already experienced a delay. They cannot see its location or whether it will happen at all. Actions use the same input bytes and number of passes in all profiles.

| Profiles | Commitments | Minimum misses | Earlier rule misses | Cost-aware misses | New rule misses | Delays experienced by new rule |
|---|---:|---:|---:|---:|---:|---:|
| Exact, no charge | 66,072 | 0 | 0 | 0 | 0 | 0 |
| Dispatch only | 66,072 | 1,464 | 2,498 | 2,059 | 2,059 | 0 |
| Delay one original | 396,432 | 12,214 | 22,446 | 18,084 | 17,185 | 111,038 |
| Delay one retry | 396,432 | 8,784 | 15,632 | 12,884 | 12,354 | 33,894 |

Each position of the delay is counted separately. Only 33,894 of 116,736 recovery-delay cases actually incurred that delay under the new rule. The difference in exposure is a consequence of scheduling. Conditioning on completed retries would give different populations to different arms.

## How the rule spends time

The [dispatcher](scripts/margin_policy.py) first considers live, promised originals in deadline order. It includes all upcoming planning charges and removes the longest job from an overloaded prefix until a feasible set remains. This is a temporary forecast. Every original promise still counts in the evaluation.

The second pass fits other work around that set. For a promised report due at time D, let F be its finish if only the retained promises ran. Until an overrun occurs, the dispatcher uses **max(F, D − 1 tick)** as the scheduling deadline for that report. With half a tick left, it holds back half a tick. With two ticks left, it holds back one. After observing a delay it stops reserving extra time. Only the next action is dispatched. The store enforces the original permissions at every commit regardless of the forecast.

The cost-aware control uses both passes with no extra reserve. The full-tick control charges a tick at the beginning of both forecasts while a delay is possible. That can discard useful reservations prematurely. The earlier rule forecasts no future fees. Its original exact-cost implementation stops on an infeasible mandatory prefix, so the [predeclared fallback](research/margin-plan.md) dispatches the earliest live promise in that situation. It fired 87,062 times across charged dispatches.

## Results including the costs

The 13 charged profiles cover 252,928 burst histories and 1,517,568 offers per rule. Excess misses are measured above the same offline lower bound. Planning is the total modeled charge in quarter ticks. Stored includes late effects.

| Rule | Missed commitments | Excess misses | Timely reports | Stored | Retry attempts | Planning quarters |
|---|---:|---:|---:|---:|---:|---:|
| Reserve available slack | 31,598 | 9,136 | 1,011,757 | 1,411,038 | 441,729 | 1,883,782 |
| Account for dispatch cost | 33,027 | 10,565 | 1,014,511 | 1,410,489 | 442,480 | 1,883,936 |
| Live promises first | 35,261 | 12,799 | 969,572 | 1,414,326 | 437,980 | 1,883,007 |
| Earlier commitment rule | 40,576 | 18,114 | 990,946 | 1,409,450 | 443,842 | 1,884,203 |
| Rolling Moore–Hodgson | 42,172 | 19,710 | 1,015,091 | 1,410,070 | 442,956 | 1,884,125 |
| Reserve a full tick | 58,311 | 35,849 | 994,603 | 1,411,534 | 441,089 | 1,883,587 |
| All originals first | 64,121 | 41,659 | 853,044 | 1,400,869 | 444,722 | 1,889,168 |
| Defer a harmful retry | 82,765 | 60,303 | 851,070 | 1,398,575 | 450,691 | 1,887,574 |

Relative to the earlier commitment rule, the new rule recovered 17,450 individual commitments and displaced 8,472. Its timely set across **all** reports gained 39,880 and lost 19,069. The simpler policy that always serves live promises first recovered 5,315 commitments without displacing any of the earlier rule's timely commitments. It delivered 42,185 fewer total timely reports than the new rule. Rolling Moore–Hodgson led in total timely reports but missed 10,574 more commitments than the new rule.

Under exact service and no scheduling charge, reserving time cost 480 timely reports versus the earlier rule. The full-tick control even missed 1,944 commitments under those favorable conditions. All totals use equal weights across scenarios. They do not estimate real workload frequencies.

## Which deadlines did the reserve change?

The [paired comparison](evidence/margin/comparison.json) isolates the reserve by comparing `margin` with `priced`. Both pay the same dispatch charge, account for future charges, use the same fallback-free scans and keep the same evaluation denominator. Across the charged profiles the reserve recovered 899 protected IDs when an original could run long and 530 when a retry could run long. It displaced **zero** protected IDs that `priced` met on time. This is an observation on these inputs. It gives no universal guarantee.

One example from the logical grid is burst 6, history 3, profile s1. X is withdrawn at tick 5 and B's original service runs one tick long. Both policies finish A and F by tick 6.5. The control then validates D, receives a refusal and runs D's clean retry before B. The reserve serves B first.

| Report | Due | Cost-aware control | With reserve |
|---|---:|---:|---:|
| B, promised and still authorized | 21 | 21.25 | **10.75** |
| D, clean regeneration after X withdrawal | 17 | **17** | 39 |

The timely count hides the exchange. This example was found after scoring and is separate from the selected Linux cases. It also shows why a policy that maximizes total timely deliveries might make a different choice.

## Selected Linux cases

The [predeclared selection](https://github.com/Abhishekpundir23/cohortguard-lab/commit/faedb806bcf606e7635f547d19af4e338d31050c) found all four examples without a fallback. Each burst used all eight rules at exact cost and one stress profile with the same changes. Times below use the original ticks. The [archived traces](evidence/margin/raw.zip) use integer quarters.

- **Save, burst 6.** X is withdrawn at 1 and A runs long. The earlier rule completes F at 11.75 against a deadline of 11. The reserve finishes it at 7.5. Both miss A and E.
- **Loss, burst 17.** Y is withdrawn at 1, B at 8 and D runs long. The new rule finishes B before its withdrawal, but F finishes at 26.5 against a deadline of 10. The earlier rule finishes F at 8.5. This is a real loss of a protected ID to the earlier rule. The cost-aware control also missed F.
- **Forced, burst 8.** B is due at 5. Its service and overrun take five ticks before the planning charge. Even first in line it finishes at 5.25. The new rule meets every other protected deadline.
- **Delayed retry, burst 7.** Recovery of A runs long. The reserve finishes E at 13 and delays C's retry until 40.25. The cost-aware control finishes E at 21.5 and C at 17.25. Both keep every protected commitment. Only the control meets C's deadline of 19.

All 64 selected Linux cases ran once without replacement. [Replay](evidence/margin/replay.json) verified 373 authorized effects, 218 timely and 155 late, from 384 offers. Eleven targets were withdrawn without release. Across all policies there were 151 denials, 144 retries and 34 missed commitments out of 208. The new rule missed four of 26 in its eight cases. These deliberately selected observations are unsuitable for estimating a production rate.

One process held eight real 4 MiB synthetic source payloads and recomputed clean reports. The container was limited to one CPU, 256 MiB and 64 tasks. Peak memory was 57,876,480 bytes, peak tasks five, CPU consumption 141,019,339 microseconds for the full batch and no out-of-memory events. There was no measurement of per-policy elapsed speed. Service, scheduling and permission clocks were scripted.

[Independent SQLite replay](scripts/margin_replay.py) checks origin sets, payload bytes, mutation order, quotas and each stored effect against the schedule. Denials leave no ledger entry. A withdrawal has an ordering but no independent timestamp. The caller trace supplies timing for those events. These tests do not establish native worker isolation or deployment readiness. [Groundhog's previous integration failures](PRESERVATION_RESULTS.md#groundhog-reproduction) remain unresolved. It was neither rerun nor modeled.

## Research context

[Cheriyan, Ravi and Skutella](https://arxiv.org/abs/2104.06210) give a proof for the fixed-duration single-machine count problem. [Goldberg and Shabtay, §§2.1–2.3](https://arxiv.org/html/2602.02748v2) study deadlines under a bounded number of processing deviations. [Ghosh, Melhem and Mossé](https://people.cs.pitt.edu/~melhem/vita/doc/00495202.pdf#page=1) reserve spare capacity for re-execution after faults. These precedents cover important parts of the scheduling idea. Whether applying a limited reserve to individually promised reports with revocable read sets contributes a distinct mechanism remains open.

The [next experiment](NEXT_WORK.md#active-milestone) is to measure actual decision, store and recovery costs before attempting a real-time holdout. No result above uses the 128 reserved bursts.

## Reproduce

The [environment record](evidence/margin/environment.json) identifies the [source revision](https://github.com/Abhishekpundir23/cohortguard-lab/commit/f1f6b86cb627b19a081d5e06d9327474bd270b32), exact commands, image, limitations and row digest. All [285 Linux tests](evidence/margin/linux-tests.log) passed. The host suite skipped 18 platform-specific tests. A separate Linux run matched the host summary and decompressed rows byte for byte.

The [screen](scripts/margin_screen.py) compares every action, reason and acknowledgment with the independent simulator. [Each archived row](evidence/margin/rows.jsonl.gz) gives one burst, event and service profile. Capitals A–F denote originals in dispatch order and lowercase letters denote retries. The [recount](evidence/margin/recount.json) derives outcomes from these orders without importing any prototype code. The [comparison check](evidence/margin/compare.py) matches 77,824 uncharged dispatch orders to the previous study and 64 diagnostic orders to the full screen.

Run from the checkout root with Python 3.12. The first part checks the archive without Docker. The second regenerates the grid. Adjust the worker count to one for a sequential screen.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/margin/SHA256SUMS
python3 -B -m scripts.drain_inputs > "$tmp/bursts.jsonl"
cmp "$tmp/bursts.jsonl" evidence/drain/bursts.jsonl
python3 -B -m zipfile -e evidence/margin/raw.zip "$tmp"
python3 -B -m scripts.margin_replay "$tmp/run-001" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/margin/replay.json
python3 -B evidence/margin/check_rows.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/margin/recount.json
python3 -B evidence/margin/compare.py > "$tmp/comparison.json"
cmp "$tmp/comparison.json" evidence/margin/comparison.json

python3 -B -m scripts.margin_screen --workers 3 "$tmp/grid"
cmp "$tmp/grid/summary.json" evidence/margin/summary.json
gzip -dc "$tmp/grid/rows.jsonl.gz" > "$tmp/new"
gzip -dc evidence/margin/rows.jsonl.gz > "$tmp/old"
cmp "$tmp/new" "$tmp/old"
python3 -B -m unittest discover -s tests -p 'test_margin.py'
```
