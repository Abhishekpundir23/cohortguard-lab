# Can we preserve every report the baseline delivers on time?

28 December 2026 · [Frozen plan](research/cover-plan.md) · [Data and replay tools](evidence/cover/)

**Only under the modeled service times.** Out of 2,048 decisions, the scheduler changed the baseline placement 44 times. Across 85 permission scenarios per decision, those changes added 258 timely acknowledgments and lost none. An unexpected extra pass on the first queued report changed the result to 301 additions and **68 losses**. All of these deadlines used logical ticks.

A simpler rule that compared only counts **in each scenario** chose exactly the same placements. The study gives no evidence of an advantage from tracking report identities in this decision. It does show why an aggregate gain alone is a poor test of preservation.

## What changed

The [last experiment](RING_RESULTS.md) maximized timely acknowledgments over a mixture of withdrawals. That could cost reports when permissions stayed unchanged. Here the reference places C on the worker whose home source first appears latest in the ready queue. For each worker choice and each event, the new rule predicts which specific reports will be on time. It rejects a choice if any reference report falls out of that set on any branch. Among the survivors it maximizes timely acknowledgments, retaining the reference on ties.

The [scheduler](scripts/cover_policy.py) builds a timeline for each action assuming no withdrawal. It partitions possible withdrawal ticks at dispatch, read and release. Two withdrawals of the same source first observed at the same check have identical earlier work. From that check on, the source is unavailable in both cases. With fixed costs and at most one change, the remaining work is determined by cancellation, retries and the first reload of each affected surviving home. One calculation per source and interval therefore supplies the timely report IDs for every tick in that interval. A withdrawal exactly at a check is visible at that check. A withdrawal after completion leaves the original releases intact.

The [independent simulator](scripts/cover_oracle.py) instead executes one event at a time. It matched all **1,044,480** nominal report sets, including the identity of each timely report. The scheduler used 103,652 intervals over 12,288 timelines, each interval evaluated for four sources, excluding constant tails after completion. This is a count of calculations. No wall-clock speedup was measured.

## Two examples from the ledgers

**A gain on queue 63.** A, B and E are warm. The workers previously read and evicted B, E and A respectively. When B loses permission at tick 25, placing C on worker 1 requires a clean retry. C still finishes by 31, but the next report for A finishes at 38 against its deadline of 37. Worker 2 can release C at 27 and A finishes at 34. Moving C preserves the other timely reports and saves A.

**A lost report on queue 80.** The earlier inputs are E, A and B. C loses permission at tick 34, after its own report has been released. With C on worker 0, the fourth queued report, for A, needs a clean retry. It finishes exactly at its deadline of 41. Adding one pass to the first queued job moves that acknowledgment to 42. The reference keeps C on worker 1 and delivers the same A report at 36 even with the extra pass. Both placements still enforce the same release policy.

These examples were selected by a [precommitted procedure](https://github.com/Abhishekpundir23/cohortguard-lab/commit/918963e326083b325211b0c289031d8c2d986f6d). The plan also sought a loss under the count-constrained rule. None existed under nominal costs, so the declared fallback ran on queue 0 with C withdrawn at 31. The fallback supplies an additional coverage check.

## Full comparison

The [frozen inputs](evidence/cover/queues.jsonl) contain 512 five-report and 512 six-report suffixes. Every queue uses all three homes, repeats at least one home and has unequal service estimates. The [two histories](research/ring-plan.md) match cache contents, ages, per-source read counts and last access, active origin counts, warm charges and overlap. Each action uses the same initial grants, source checks, escrow, event visibility and one clean same-slot retry for collateral denial. Only the controller can commit.

For each history and queue the six candidate actions are to reuse any worker or restart any worker before C. Each action faces unchanged permissions and all single withdrawals of A, B, E or C at ticks 25 through 45. Each profile contains 174,080 queue-history-event combinations and 1,653,760 offers including three common warmups and C. The exact same decisions are evaluated on both profiles. The second adds one pass to q0 on every attempt. The scheduler knows neither the realized event nor the extra work.

| Rule | Nominal timely | Added | Lost | Extra pass timely | Added | Lost |
|---|---:|---:|---:|---:|---:|---:|
| Preserve every timely ID | 1,332,666 | 258 | 0 | 1,242,781 | 301 | 68 |
| Preserve each branch's count | 1,332,666 | 258 | 0 | 1,242,781 | 301 | 68 |
| One ID-preserving action for both histories | 1,332,444 | 36 | 0 | 1,242,558 | 56 | 46 |
| Farthest next use | 1,332,408 | 0 | 0 | 1,242,548 | 0 | 0 |
| Protect most pending work | 1,331,410 | 9,435 | 10,433 | 1,240,231 | 10,048 | 12,365 |
| Maximize total across 85 branches | 1,336,777 | 10,243 | 5,874 | 1,242,425 | 9,825 | 9,948 |
| Previous nine-branch rule | 1,323,373 | 14,294 | 23,329 | 1,208,348 | 14,190 | 48,390 |

Added and lost count individual report IDs relative to farthest next use on the same profile, history and event. The common action must preserve the reference for both histories before it can compete on their joint score. The unrestricted total maximizer earns more nominal credits while dropping thousands of reference IDs. It exchanges different reports at equal counts in five nominal events.

- **Small nominal gain.** The ID rule adds timely reports in 153 event comparisons, improving the fraction of timely offers by 0.0156 percentage points. All 44 changed decisions reuse a worker. When permissions stay unchanged, the reference and ID rule deliver the same sets on both profiles.
- **No separation from counts.** An [additional check](evidence/cover/eligibility.json) compared all 10,240 non-reference alternatives. Of these, 2,109 exchange different reports at equal counts in at least one event. Each such alternative loses on count in some other event. Exactly the same 102 alternatives pass both filters, including ties. This does not prove the two filters equivalent on other workloads.
- **Timing uncertainty matters.** The extra pass causes at least one loss for 18 of the 44 changed decisions, across 51 event comparisons. Of the 68 lost reports, 65 were timely under both nominal choices. Three became timely for the reference only after the perturbation. Across both profiles, 210 additional timely IDs coincide on the same queue, history and event. No probabilities were learned from these synthetic scenarios.

## What ran on Linux

The [selected diagnostics](scripts/cover_fixture.py) used real source-dependent 4 MiB payloads, three logical caches in one CPython process, and a separate SQLite ledger per case. The first batch completed all 144 cases with no replacements. The container limit was one CPU, 256 MiB and 64 tasks. Recorded batch usage was 173,439,632 microseconds of CPU, peak memory of 60,346,368 bytes, six peak tasks and zero out-of-memory events. These counters describe the whole fixture. The study measures neither process containment nor actual service latency.

The [read-only replay](scripts/cover_replay.py) checks the authority audit, pre-dispatch observations, report values, complete source sets, retirements, releases and acknowledgment ticks against the independent simulation. The clock and cache eviction observations come from the harness. The [standalone recount](evidence/cover/check_rows.py) reads the frozen file, verifies all seven choices from nominal masks, reselects the three diagnostics and matches all 144 recorded timely sets. These selected runs cover both histories, both service profiles, unchanged and selected withdrawals, and all six actions. They do not estimate how often permission changes occur.

| Selected queue | Runs | Offers | Authorized releases | Timely | Late | Withdrawn before dispatch |
|---|---:|---:|---:|---:|---:|---:|
| 63, gain | 48 | 432 | 360 | 356 | 4 | 72 |
| 0, fallback | 48 | 432 | 432 | 352 | 80 | 0 |
| 80, overrun | 48 | 432 | 432 | 422 | 10 | 0 |
| Total | 144 | 1,296 | 1,224 | 1,130 | 94 | 72 |

No unauthorized release appeared in the [audited ledgers](evidence/cover/replay.json). Ten of 16 clean retries met their deadline. These figures count fixed actions once each. They are separate from the full logic comparison and from [previous Groundhog diagnostics](PRESERVATION_RESULTS.md#groundhog-reproduction).

## Prior work and limits

- [Feitelson and Mu’alem Weil on conservative backfilling](https://www.cs.umd.edu/~hollings/cs818z/s99/papers/feitelson.pdf#page=3) protect earlier jobs against start delays. This study only protects membership in the set of timely reports, so a report may finish later within its deadline.
- [Iancu and Trichakis, Definition 1](https://web.mit.edu/nitric/www/PRO.pdf#page=5) describe dominance across scenarios. Here each coordinate is one report's timely status for a particular event. This is a comparison with one baseline. No worst-case optimality result is claimed.
- [Alur and Dill on clock regions](https://www.cis.upenn.edu/~alur/TCS94.pdf#page=20) group clocks according to relevant transition distinctions. The much narrower discrete intervals used here rely on fixed durations, serialized execution and a single withdrawal.

There is no proven novelty or deployment guarantee. The scheduler sees sensitive read metadata. Release checks do not establish timing confidentiality. The current rule can fail when actual work differs from its estimate. The [next experiment](NEXT_WORK.md) will test whether useful choices remain when a range of service times must be covered.

## Reproduce

Use Python 3.12 at the checkout containing these results. [Commands and environment](evidence/cover/environment.json) identify the [implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/82f20a4ecb2b73c502b9433e0c84f102448cc686), inputs and container settings. [All 249 Linux tests](evidence/cover/linux-tests.log) passed. The host and Linux runs agreed on the exact queue file, [summary](evidence/cover/summary.json) and decompressed [per-action records](evidence/cover/rows.jsonl.gz).

Each JSON line stores one queue, decisions by history, and an array of 85 integers per action, history and profile. Each integer represents the timely report set with bits 0 through 2 for the warmups, bit 3 for C and bit 4 onward for the queued reports. Index 0 is unchanged, followed by tick-major withdrawals in A, B, E, C order. The [recount](evidence/cover/recount.json) and eligibility analysis can run without Docker.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/cover/SHA256SUMS
python3 -B -m scripts.cover_queues > "$tmp/queues.jsonl"
cmp "$tmp/queues.jsonl" evidence/cover/queues.jsonl
python3 -B -m zipfile -e evidence/cover/raw.zip "$tmp"
python3 -B -m scripts.cover_replay "$tmp/run-001" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/cover/replay.json
python3 -B evidence/cover/check_rows.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/cover/recount.json
python3 -B evidence/cover/eligibility.py > "$tmp/eligibility.json"
cmp "$tmp/eligibility.json" evidence/cover/eligibility.json
python3 -B -m scripts.cover_screen "$tmp/grid"
cmp "$tmp/grid/summary.json" evidence/cover/summary.json
gzip -dc "$tmp/grid/rows.jsonl.gz" > "$tmp/rebuilt"
gzip -dc evidence/cover/rows.jsonl.gz > "$tmp/recorded"
cmp "$tmp/rebuilt" "$tmp/recorded"
python3 -B -m unittest discover -s tests -p 'test_cover.py'
```
