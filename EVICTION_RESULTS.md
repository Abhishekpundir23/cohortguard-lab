# When an evicted input still affects a report

28 December 2026 · [Implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/7e39d11652f3b60817648e8ed97ccb90d7bae178) · [Data and checks](evidence/eviction/)

A worker can evict a customer's data while the permission to release its next report still depends on that customer. We tested whether knowing the earlier reads helps a scheduler pick a worker before any permission changes.

**The best placement depended on read history in 3,732 of 12,096 paired queues.** A scheduler using that history earned 5,414 more on-time reports than the strongest decision common to each pair, out of 1,296,000 offers under the assumed event mix. Two limits matter. A single yes/no answer reproduced every choice in this design. When permissions changed later, protecting the worker with more pending work earned 7,746 more reports than the history-aware scheduler. All deadlines used simulated time.

## A decision that changes

Two workers keep A and B warm respectively. Each has read one other source and evicted its payload without ending the worker's epoch. At tick 16, C is due at 19, then A at 25 and B at 26. Each report takes one pass. The scheduler either adds C to a worker or retires that worker and starts a clean one for C. Values below count timely releases over the nine modeled branches, including the two initial reports each time. Higher is better.

| Earlier inputs evicted by slots 0, 1 | Mix on 0 | Mix on 1 | Reset 0 | Reset 1 |
|---|---:|---:|---:|---:|
| B, D | **37** | 35 | 20 | 25 |
| D, A | 35 | **36** | 20 | 25 |

The first worker still depends on B in the first history and D in the second. Suppose D loses permission at tick 18. Using the worker that saw D causes a collateral rejection at 19. The store can accept a clean retry of C at 23, past its deadline. Both queued reports also miss. The other worker delivers all five offers on time. Which worker to use reverses between the two histories.

Selecting once per history earns 73 across both rows. The best single column earns 72. Replaying those decisions with changes at 23 instead earns 35 against 36. A second diagnostic, selected from the three-report grid, uses C due at 22 then A, A, B due at 25, 27, 29. Its unique best action changes from resetting slot 1 to mixing on slot 1. It earns 89 against 88. Both queues are explanatory examples drawn from the evaluated space.

## What was held equal

The [fixture](scripts/eviction_fixture.py) starts each slot, commits one warm report, scans a second input privately, scans one cached input again and drops the second payload. The repeated scan reads D when D was prefetched, otherwise the resident. In both histories each slot has three reads and two distinct origins. Total reads by source are A twice, B twice, D twice and C zero. Both warm releases, grant terms, charges, worker ages, home keys, service estimates, ready order and clock are matched. Warm reports finish at ticks 4 and 12. Private scans produce no release. The second eviction ends at 16.

The two histories differ in which worker read each input. A rule that sees per-source recency, how many distinct workers saw each source or whether slot 0 saw B can distinguish them. The comparison only bounds rules restricted to the shared observations. It does not establish that full read sets are necessary for scheduling.

The controller always tracks the complete read history until retirement. Every action uses the same four grants, tenant, store, current-authority checks, tick ordering and escrow. A required input that loses permission cancels its work. A rejected report whose own input remains authorized gets one clean retry on the same slot. A subsequent home report resets its slot if the warm copy is missing or an old read has lost permission. No policy can authorize release or change this recovery path.

## How the choices were scored

The [scheduler](scripts/eviction_policy.py) gets the current queue and exposure sets. It counts deadlines crossed by reset, reload and retry delays. Startup costs one tick, loading costs two and each pass costs one. After C there are two bookkeeping ticks. A withdrawal takes precedence at its tick. An acknowledgment exactly at the deadline counts.

For each history and action it sums nine equally weighted outcomes. One has no change. Four revoke A, B, C or D at tick 18, and four do so at 21. The scheduler sees no actual future event. For each fixed action an independent [simulator](scripts/eviction_oracle.py) replays the transitions and must agree with all nine forecasts. It then evaluates four later changes at tick 23 with decisions frozen. These scenarios test sensitivity to time. The weights are assumptions, and the later changes are exploratory.

Let `S(h,a)` be the sum over the nine cases. The informed score is `sum_h max_a S(h,a)`. The restricted rule even knows the two possible histories and their equal weights. Its best score is `max_a sum_h S(h,a)`. Any randomized choice based only on the matched view averages those column totals and cannot beat their maximum in expectation. A positive gap requires disjoint optimal action sets. Merely choosing differently on a tie earns no such distinction. Both rules break ties by keeping the next needed home clean, then preferring mixing and then lower slot index.

The [grid](scripts/eviction_screen.py) covers all two- and three-report suffixes containing both A and B, one or two passes per report, all nondecreasing deadlines from 22 through 29 and C due at 19 or 22. It evaluates four actions, two histories and 13 branches on each queue. Tests also rename all four sources in all 24 ways for both diagnostics. Renamings have no extra weight.

| Suffix length | Pairs | No shared optimum | Different unique optima | Informed | Best shared choice | Gain |
|---|---:|---:|---:|---:|---:|---:|
| 2 | 576 | 176 | 176 | 38,554 | 38,324 | 230 |
| 3 | 11,520 | 3,556 | 3,350 | 818,018 | 812,834 | 5,184 |

On the modeled branches the informed rule won 6,342 individual comparisons, tied 204,520 and lost 6,866. Some wins preserved several reports at once. The net gain amounts to 0.42 percentage points of all offers. It does not imply fewer losses per event.

| Rule | No change | Change at 18 | Change at 21 | Modeled total | Change at 23 |
|---|---:|---:|---:|---:|---:|
| Full history | 130,008 | 313,542 | 413,022 | 856,572 | 410,958 |
| One bit with known pair | 130,008 | 313,542 | 413,022 | 856,572 | 410,958 |
| Best shared choice for modeled mix | 129,968 | 308,664 | 412,526 | 851,158 | 410,454 |
| Always mix where old input is pending | 132,800 | 296,768 | 405,936 | 835,504 | 411,116 |
| Always mix on the other slot | 132,800 | 286,272 | 405,936 | 825,008 | 411,116 |
| Next use / fewer origins with next-use tie | 132,800 | 294,368 | 415,208 | 842,376 | 416,328 |
| Previous weighted loss / reload first | 132,800 | 295,328 | 415,208 | 843,336 | 414,576 |
| Preserve most pending work | 132,800 | 290,800 | 410,784 | 834,384 | 418,704 |
| Always reset 0 or always reset 1, each | 79,984 | 294,448 | 306,544 | 680,976 | 298,168 |

The one-bit control asks whether slot 0 previously saw a source pending on the other slot. Because there are just two known histories, the answer determines both sets. The control then uses the same deadline arithmetic. The two simple mixing rules test the bit without that arithmetic.

Even the apparent 504-credit advantage over the shared rule at 23 depends on ties. Across the shared rule's equally good modeled decisions, post-hoc late scores range from 407,880 to 411,308. The informed score lies inside that interval. The model also costs 2,792 credits against next use on unchanged permissions. See the [full breakdown](evidence/eviction/summary.json) for policies, action counts and outcomes by length.

## What ran in Linux

All 208 diagnostic cases completed once. Each ran real 4 MiB source-dependent scans, two in-process worker caches and an independent SQLite ledger. The fixture checks by weak reference that the evicted Python object is gone. This does not demonstrate secure memory erasure or process isolation. A single container had one CPU, 256 MiB and a 64-process limit. Its peak memory was 55,324,672 bytes, peak task count six and CPU usage delta 137,535,372 microseconds, with no out-of-memory events. Those are batch measurements. There is no per-policy wall-clock comparison here.

[Replay](scripts/eviction_replay.py) audits every grant and effect, replays ordered reads and retirements, recomputes report values and checks captured origins including evicted inputs. It checks the trace against the logical model. The broker supplies the synthetic event clock. The ledger establishes operation order and authority, without independently observing eviction or elapsed time.

| Offers across all fixed actions | Stored | Timely | Late | Withdrawn before dispatch | Denied at read | Required source lost during work |
|---:|---:|---:|---:|---:|---:|---:|
| 1,144 | 1,016 | 836 | 180 | 96 | 4 | 28 |

All 32 clean repairs reached the store, six on time. No unauthorized release appeared in the audited ledgers. The [replay totals](evidence/eviction/replay.json) count each fixed action once. They are separate from the grid and from the earlier [server process comparison](BASELINE_RESULTS.md). Groundhog's [integration failures](PRESERVATION_RESULTS.md) remain unresolved. This study provides no speed comparison with it.

## Relationship to prior work

[Stateful LIO](https://people.kth.se/~buiras/publications/nordsec2014.pdf#page=2) already describes tracking the labels of earlier inputs and checking each against policy at write time. [FlowFence](https://www.usenix.org/system/files/conference/usenixsecurity16/sec16_paper_fernandes.pdf#page=14) discusses sanitizing a reused sandbox when occupants' taints differ. [SCIFFS](https://enck.org/pubs/polinsky-sacmat21.pdf#page=8) isolates individual handler invocations inside a warm container. Together with [prior scheduling work](research/placement-prior-art.md), these limit the claim to a measured distinction between information available to two schedulers in this fixture. Novelty remains open.

## Reproduce

From the repository root, use Python 3.12. The [environment](evidence/eviction/environment.json) records the source revision, container template and commands. Use a fresh temporary directory.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/eviction/SHA256SUMS
python3 -B -m zipfile -e evidence/eviction/raw.zip "$tmp"
python3 -B -m scripts.eviction_replay "$tmp/run-001" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/eviction/replay.json
python3 -B evidence/eviction/check_rows.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/eviction/recount.json
python3 -B -m scripts.eviction_screen "$tmp/grid"
cmp "$tmp/grid/summary.json" evidence/eviction/summary.json
gzip -dc "$tmp/grid/rows.jsonl.gz" > "$tmp/rebuilt"
gzip -dc evidence/eviction/rows.jsonl.gz > "$tmp/recorded"
cmp "$tmp/rebuilt" "$tmp/recorded"
python3 -B -m unittest discover -s tests -p 'test_eviction.py'
```

The [independent recount](evidence/eviction/check_rows.py) checks the complete grid, derives optimal actions directly from saved scores and ties every diagnostic acknowledgment back to the grid. The host and Linux screens agreed byte for byte after decompression. All [228 Linux tests](evidence/eviction/linux-tests.log) passed. For the next experiment see [NEXT_WORK.md](NEXT_WORK.md).
