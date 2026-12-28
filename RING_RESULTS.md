# Does it matter which other source a worker read?

28 December 2026 · [Frozen plan](research/ring-plan.md) · [Score tables and ledgers](evidence/ring/)

**Yes, for some schedules.** All three workers kept the same home inputs warm in both histories. A permission change delayed different reports depending on which additional source each worker had read. In 5,796 of 35,280 paired queues no single placement was optimal for both histories.

The size of the gain argues against deploying this scheduler. Under the assumed mix of changes it gained 6,786 timely acknowledgments over the best shared action, or 0.14 percentage points of 4,872,960 offers. When changes came later it lost six against that shared rule and 27,744 against a simpler rule that keeps the next needed workers warm. No wall-clock advantage or new security guarantee follows from these synthetic deadlines.

## A choice between reuse and restart

At tick 24 the workers have A, B and E warm, respectively. Each has evicted one other source. The [previous experiment](EVICTION_RESULTS.md) let a scheduler identify the history by asking whether the earlier input was pending. Here the answer is always yes. A new C report needs one pass by tick 30. Next come A with one pass by 31, B with two by 31 and E with one by 36.

The [selection rule](research/ring-plan.md#diagnostic-and-limits) picked this example from the length-three grid for its large gain. The table counts on-time reports across nine modeled scenarios per history, including three warmups each time.

| Evicted inputs on slots 0, 1, 2 | Reuse 0 | Reuse 1 | Reuse 2 | Restart 0 | Restart 1 | Restart 2 |
|---|---:|---:|---:|---:|---:|---:|
| B, E, A | 42 | **45** | 44 | 39 | 42 | 42 |
| E, A, B | 42 | 42 | 43 | 37 | **44** | 42 |

The history-aware choice gets 89. The best common column gets 87. For example, if A loses permission at tick 26, slot 1 can deliver C at tick 27 in the first history. In the second history that worker previously read A. Its mixed report is refused and the clean retry finishes at 31, too late. Proactively restarting slot 1 delivers C at 28. The same choices score 41 against the common choice's 45 across the four later changes per history.

## What information the scheduler used

The [fixture](scripts/ring_fixture.py) records every authorized read for the lifetime of a worker epoch. Each warm report finishes at 4, 11 or 18. After each, that worker privately loads, scans and evicts an extra payload. At ticks 21, 22 and 23 the workers refresh A, B and E in that order. No worker retires during preparation.

The [replayed prefix](evidence/ring/replay.json) matches across all 156 ledgers. Each worker has three reads, two distinct origins and one other pending source. Each home has three reads on two workers. Per-source last access, warm charges, slot ages, cache keys, grants and queue also match. The earlier worker-by-source read associations still differ. A bit identifying the direction of the rotation would still encode the whole distinction if a scheduler knew this design. This test only removes the earlier overlap shortcut.

The [scheduler](scripts/ring_policy.py) estimates the deadline cost of a clean retry **once per source**. Losing A cancels the A jobs. It also forces another worker, the one that previously read A, to reload its own source when that worker is next needed. Some reports may already miss their deadline after this reload. Charging another lost report for a retry would double-count them.

For each home source, the scheduler counts how many additional deadlines a four-tick retry would cross after those cancellations and reloads. Reusing a slot incurs the sum of these losses for its two origins, plus twice the deadline cost of a cold home if C disappears. The factor two represents C being withdrawn during or after its scan. A proactive restart costs one tick before C and a cold home on its next use, counted once even if a withdrawal would also force that reload. The local approximation ignores reloads on workers other than the one chosen.

The optimizer cannot release a report. The same controller, escrow, current grants, event order, retirement rules and one same-slot clean retry apply to every action. A withdrawal wins clock ties. An acknowledgment at its deadline counts. Late authorized acknowledgments remain stored. There is no modeled fee for scheduling itself.

## What the grid showed

The [protocol commit](https://github.com/Abhishekpundir23/cohortguard-lab/commit/8795bb286d3a16f80c86f4f6fe36e8b616a48953) precedes scoring in local history. The complete matrix includes two equally weighted histories, six placements and 13 event branches per queue. The [independent simulator](scripts/ring_oracle.py) agreed on all 423,360 modeled action totals. The [screen](scripts/ring_screen.py) kept each choice fixed when evaluating later changes.

The best common rule knows the two possible histories and all the weights. It maximizes the sum of both histories' scores for one action. A randomized rule seeing only the matched observations can at most average the same column totals. The informed rule maximizes separately within each history. Both rules prefer reuse on ties, then the home needed latest. The comparison measures the value of extra information under the assumed weights. It does not measure prediction accuracy.

| Queued home reports | Paired queues | Disjoint optimal sets | Different unique optima | Modeled gain | Later gain |
|---|---:|---:|---:|---:|---:|
| [Three](evidence/ring/length-3.json) | 11,520 | 1,320 | 990 | +1,494 | +480 |
| [Four](evidence/ring/length-4.json) | 23,760 | 4,476 | 3,600 | +5,292 | −486 |

| Rule | No change | Tick 26 | Tick 29 | Modeled total | Tick 31 |
|---|---:|---:|---:|---:|---:|
| Source-specific retry costs | 514,770 | 1,285,644 | 1,651,638 | 3,452,052 | 1,692,192 |
| Best shared action | 514,920 | 1,280,418 | 1,649,928 | 3,445,266 | 1,692,198 |
| Best reuse with history | 518,952 | 1,250,988 | 1,662,096 | 3,432,036 | 1,717,632 |
| Local approximation | 508,950 | 1,293,702 | 1,629,054 | 3,431,706 | 1,663,392 |
| Farthest next use | 518,952 | 1,242,984 | 1,662,096 | 3,424,032 | 1,719,936 |
| Protect most work | 518,952 | 1,228,980 | 1,651,728 | 3,399,660 | 1,708,656 |
| Evicted source due latest | 518,952 | 1,205,628 | 1,603,332 | 3,327,912 | 1,680,180 |
| Evicted source has least work | 518,952 | 1,215,588 | 1,642,536 | 3,377,076 | 1,687,056 |
| Always restart one fixed slot, each | 344,608 | 1,230,880 | 1,266,160 | 2,841,648 | 1,229,412 |

Against the shared rule the informed policy won 14,670 modeled events, tied 605,778 and lost 14,592. For later changes it won 3,918, tied 273,804 and lost 4,518. Across equally good modeled tie choices the later scores range from 1,671,348 to 1,694,178 for the informed rule and 1,680,726 to 1,693,488 for the shared rule. These are post-hoc bounds. Neither reaches farthest next use.

### How dependent is this gain on restarts and event timing?

Two [post-hoc checks](evidence/ring/sensitivity.json) use the saved scores without tuning the policies.

- With proactive restarts removed from both menus, the informed rule still gains 4,860 over the best common reuse decision. Of the 4,590 different unique optima with all actions available, 2,904 switch between workers without proactively restarting either.
- With unchanged permissions the informed policy loses 4,182 credits across 3,708 comparisons against farthest next use, with zero wins. Across the eight modeled withdrawals it gains 32,202. If a fraction p of cases see one of those eight events uniformly and the rest see no change, the expected difference is proportional to `(1 - p) × (−4182) + p × (32202 / 8)`. Each queue has equal weight, so the larger four-report grid has more influence. The break-even fraction is **50.95%**. This is a property of these frozen choices on this grid. There is no evidence that half of real dispatches experience such withdrawals. With only unchanged and tick-31 cases the informed rule trails at every mixture.

## What ran in Linux

One CPython process hosted three logical worker caches, with one CPU, 256 MiB of memory and a 64-task limit. Each input had a real 4 MiB source-dependent payload. The fixture checks the evicted object's lifetime by weak reference. This check establishes neither memory sanitization nor process containment. The entire batch used 136,982,021 microseconds of CPU, peaked at 59,994,112 bytes and six tasks, and recorded no out-of-memory events. These counters cannot establish relative wall-clock performance.

All 156 selected cases finished on the first batch. [Read-only replay](scripts/ring_replay.py) audited grant and effect history, checked scan values, reconstructed exposure after eviction and reconciled every acknowledgment with the independent event simulation. The ledger records ordered operations. The harness supplies the event clock and cache observations.

| Offers | Authorized releases | Timely | Late | Withdrawn before dispatch | Denied at read | Required source lost during work |
|---:|---:|---:|---:|---:|---:|---:|
| 1,092 | 978 | 745 | 233 | 90 | 2 | 22 |

No unauthorized release appeared in the ledgers. All 24 clean retries reached storage and none earned a timely credit. The [independent recount](evidence/ring/check_rows.py) checks the exact grid order, reselects the diagnostic from the recorded scores, and matches the 156 traces to it. The diagnostic is counted separately from the grid. This work leaves the [earlier Groundhog results](PRESERVATION_RESULTS.md#groundhog-reproduction) unchanged.

## Prior work and boundary

- [Mills, Chandrasekaran and Mittal](https://arxiv.org/abs/1503.02654) model shared failure dependencies in replica placement. This experiment holds the number of workers affected by each home withdrawal fixed. Their queued jobs and deadlines can differ.
- [Van den Akker and Hoogeveen](https://ics-websites.science.uu.nl/docs/vakken/stt/Number-of-late-jobs-stochastic.pdf#page=1) distinguish the expected number of timely jobs from individual completion probability requirements. Aggregate credits here imply no per-report reliability threshold.
- [Trapeze, pp. 12–13](https://cs.stanford.edu/~keithw/www/oopsla18main-p192-p.pdf#page=12) discusses scheduling decisions that depend on confidential information. This lab trusts the scheduler with read metadata. Observing worker choices or delays could reveal something about that metadata. Auditing releases alone provides no timing confidentiality guarantee.

The narrow result is a reproducible difference between two information sets on a fixed synthetic workload. It does not establish novelty. The [next experiment](NEXT_WORK.md) asks whether a scheduler can protect ordinary work when permission changes are rare.

## Reproduce

Use Python 3.12 in the checkout containing this evidence. [Environment and commands](evidence/ring/environment.json) include the implementation revision, input hashes, Linux limits and template for a new batch. The Mac and Linux grids matched byte for byte after decompression. All [238 Linux tests](evidence/ring/linux-tests.log) passed, including all 24 source renamings for the selected example.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/ring/SHA256SUMS
python3 -B -m zipfile -e evidence/ring/raw.zip "$tmp"
python3 -B -m scripts.ring_replay "$tmp/run-001" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/ring/replay.json
for script in check_rows sensitivity
do
  python3 -B "evidence/ring/$script.py" > "$tmp/$script.json"
done
cmp "$tmp/check_rows.json" evidence/ring/recount.json
cmp "$tmp/sensitivity.json" evidence/ring/sensitivity.json
python3 -B -m scripts.ring_screen "$tmp/grid"
cmp "$tmp/grid/length-3.json" evidence/ring/length-3.json
cmp "$tmp/grid/length-4.json" evidence/ring/length-4.json
gzip -dc "$tmp/grid/rows.jsonl.gz" > "$tmp/rebuilt"
gzip -dc evidence/ring/rows.jsonl.gz > "$tmp/recorded"
cmp "$tmp/rebuilt" "$tmp/recorded"
python3 -B -m unittest discover -s tests -p 'test_ring.py'
```
