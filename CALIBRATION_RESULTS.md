# Can one clock unit explain the report store?

28 December 2026. **No.** The prior model implies a tick of 0.020 ms from scheduling decisions, 2.052 ms from original stores and 30.222 ms from clean regeneration. Both comparisons failed the [registered factor-of-two test](research/calibrate-plan.md). We will keep the [earlier simulated results](MARGIN_RESULTS.md) in their original units and use separate component costs in the next prototype.

The operational difference matters when a permission changes. A refused release took 0.379 ms at the median. Rebuilding a still-allowed report from its target alone took 151.112 ms before the new store call. A nonpreemptive scheduler can keep several other authorized reports waiting during that scan. Whether changing its order helps under real deadlines remains open.

## What ran

We froze the [plan and case list](https://github.com/Abhishekpundir23/cohortguard-lab/commit/dc347e74d698c1ce27c7881db43faec5d5cf615b) before timing. [Implementation and tests](https://github.com/Abhishekpundir23/cohortguard-lab/commit/2addf62637e8dc199d0e61a604a9b76ee07fa43f) include the instrumented store, data checks and a separate retrospective analysis. The [environment record](evidence/calibrate/environment.json) gives exact commands, versions and run order.

Each case prepared six reports in separate worker epochs, retained eight 4 MiB synthetic source payloads, retired the workers and opened a new service interval. Each rule received the same initial grants, source dependencies, immutable captures, scripted changes and opportunity for one clean retry after collateral refusal. The scheduler could only select work. The store rechecked origin and grant authority transactionally, including on retry. Each case used a fresh ledger. All operations ran in one process. A clean epoch here is a logical change of worker state.

We kept the prior dispatch fee and scripted event ordering on a **logical clock**. The broker published changes through the controller before showing the completed withdrawal to the scheduler. No sleep or added store work simulated a cost. A separate [monotonic nanosecond clock](https://docs.python.org/3.12/library/time.html#time.monotonic_ns) measured real code, scans and SQLite transactions. Physical deadlines and concurrent revocation were outside this pilot.

- Five warmups on burst 0 were recorded and checked separately. Four previously scored bursts had five policy rotations each, giving 100 measured cases. We used burst 8 unchanged, burst 6 with X withdrawn, burst 7 with Y then X withdrawn and burst 17 with Y then B withdrawn. No reserved burst was scored.
- All 105 cases finished in the registered order. No case was skipped, replaced or failed. [Replay](evidence/calibrate/replay.json) checked the ledger, payloads, dispatch choices and observer intervals. The [independent recount](evidence/calibrate/recount.json) matched all 105 orders with the preceding simulation and checked all 80 paired comparisons.
- Of 600 measured offers, **580 produced authorized effects**. The 195 refused attempts led to 175 clean retries. The remaining 20 reports lost target authority without a release. No unauthorized effect appeared in replay. Refused calls leave no mutation, so their timing depends on caller records. Ordering checks cannot authenticate a clock.
- The one-CPU Linux container had 256 MiB and 64 tasks available. Peak cgroup memory was 79,216,640 bytes and peak task count was six. The batch used 141.014 CPU seconds across setup, warmups and measurements. There were 140 throttled periods and no recorded out-of-memory event. No other lab test ran alongside it. The host was shared.

## Where time went

All durations are milliseconds. p90 uses nearest rank. The [full distributions](evidence/calibrate/summary.json) preserve nanoseconds. A successful or refused store call includes the authority check. A rebuild includes the observed read and scan and excludes time spent publishing nested changes. Preparation includes grant registration, input creation, original captures, retirement and reopening. Service runs from just before scheduler initialization through the last result and any remaining publication, including instrumentation but excluding evidence export.

| Operation | Count | Minimum | Median | p90 | Maximum |
|---|---:|---:|---:|---:|---:|
| Before service | 100 | 1197.372 | 1225.133 | 1294.927 | 1358.425 |
| Initialize scheduler | 100 | 0.006791 | 0.007916 | 0.010209 | 0.050583 |
| Choose next action | 775 | 0.001459 | 0.005000 | 0.008375 | 0.029000 |
| Publish grant change | 125 | 3.824 | 4.019 | 4.250 | 17.003 |
| Check authority inside store | 775 | 0.072333 | 0.096709 | 0.136417 | 0.335458 |
| Successful store call | 580 | 5.678 | 6.568 | 7.129 | 21.106 |
| Refused store call | 195 | 0.302 | 0.379 | 0.472 | 0.751 |
| Log refusal in memory | 195 | 0.000291 | 0.000458 | 0.000625 | 0.000833 |
| Read and scan inside rebuild | 175 | 68.226 | 135.373 | 201.293 | 231.810 |
| Rebuild less publication | 175 | 83.473 | 151.112 | 216.957 | 252.263 |
| Full service | 100 | 36.880 | 376.338 | 566.491 | 609.824 |

The first warmup's subsequent settings probe reported SQLite 3.46.1, DELETE journaling, synchronous FULL, foreign keys on and 4 KiB pages. SQLite describes synchronization work in [rollback journal commits](https://www.sqlite.org/atomiccommit.html) and the [synchronous setting](https://www.sqlite.org/pragma.html#pragma_synchronous). We timed whole calls on a Docker bind mount on an external volume. We did not isolate flush cost or test storage durability.

### Decision on a shared unit

| Nominal label | Successful original calls | Original median (ms) | Rebuilds with this many passes | Net rebuild median (ms) |
|---:|---:|---:|---:|---:|
| 1 | 75 | 6.639 | 25 | 85.027 |
| 2 | 0 | Unobserved | 75 | 149.408 |
| 3 | 180 | 6.507 | 75 | 214.804 |
| 4 | 150 | 6.217 | — | — |

All 50 original attempts labeled 2 were refused. Their successful retries cannot fill that gap. The four-level ordering test is unresolved under the registered rule. Observed original medians declined as labels increased. These labels were assigned independently of the work. Scan medians increased strictly across all three pass counts.

The candidate tick divides each successful original duration by its own label before taking the median. Its acceptance interval is 1.026–4.105 ms. Four times the median decision is below it. The median of each net rebuild divided by three plus its pass count is above it. The shared unit fails even without resolving the missing group.

## Five rules on the same inputs

Each row has 20 measured cases and 35 retries. Decision and total planning columns are medians in microseconds. Planning includes initialization and every choice in a case. Service is the median in milliseconds. The last column counts **logical** timely reports only.

| Rule | Stored | Refusals | Decision (µs) | Planning (µs) | Service (ms) | Logical timely |
|---|---:|---:|---:|---:|---:|---:|
| Available slack | 115 | 40 | 5.916 | 56.103 | 373.611 | 75 |
| Cost-aware control | 115 | 40 | 5.584 | 52.603 | 375.408 | 85 |
| Live promises first | 115 | 40 | 3.083 | 39.001 | 374.178 | 80 |
| Earlier commitment rule | 115 | 40 | 5.125 | 52.021 | 379.073 | 85 |
| Rolling Moore–Hodgson | 120 | 35 | 4.875 | 50.313 | 374.597 | 90 |

With target B withdrawn, rolling Moore–Hodgson released B before the scripted change in all five repetitions. The other four rules did not. All runs still required the current grant at release. Across all rules the logical clock counted 415 timely responses, including 360 out of 375 protected promises.

The next table subtracts the control's service time from the available-slack rule within each burst and repeat. Negative means the available-slack rule finished earlier. All differences are milliseconds.

| Compared with | Earlier | Tied | Later | Minimum | Median | p90 | Maximum |
|---|---:|---:|---:|---:|---:|---:|---:|
| Cost-aware control | 11 | 0 | 9 | -69.499 | -0.332 | 5.085 | 5.583 |
| Live promises first | 9 | 0 | 11 | -21.098 | 0.655 | 3.508 | 12.846 |
| Earlier commitment rule | 8 | 0 | 12 | -26.960 | 0.448 | 3.339 | 13.269 |
| Rolling Moore–Hodgson | 11 | 0 | 9 | -14.291 | -0.679 | 6.418 | 18.138 |

Absolute deviations from each burst and rule's five-run median, divided by that median, had a pooled median of 0.51%, p90 of 2.92% and maximum of 17.75%. The largest within-group range was 18.20% of its median. These repeats share a process, host and input. As discussed by [Kalibera and Jones](https://arxiv.org/abs/2007.10899), timing variation can arise at multiple levels. This small selected panel supports no claim of a faster policy.

## Exploratory check after the pilot

Can separate estimates account for the time spent on a **known** sequence? For each of the four bursts, the [standalone recount](evidence/calibrate/check.py) excluded all 25 runs of that burst and fit both estimates to the other 75. The scalar uses the training tick times the completed logical schedule length. The component estimate adds training medians for initialization, decisions, changes, successful stores, refusals and refusal logging. It draws a line through the median net rebuild costs at the lowest and highest available pass counts. Excluding burst 7 required extrapolating one pass from two and three.

| Absolute error relative to measured service time | Median | p90 | Maximum |
|---|---:|---:|---:|
| One tick | 79.53% | 85.58% | 86.60% |
| Separate costs | 1.00% | 3.87% | 14.19% |

Both methods had the realized action sequence. The separate estimate also used actual outcomes. The four bursts yield only four distinct logical lengths and five component mixes. Repetitions reuse those mixes. The analysis can explain duration after completion. It cannot forecast unknown permission changes, rank schedulers or establish improvement in deadline delivery.

## Next step and limits

The [real-time proposal](research/calibrate-holdout.md) starts with previously scored bursts, independent change publication and measured acknowledgments. Leave the 128 reserved inputs untouched until that implementation and its protocol are frozen. This is a synthetic server workload. Containment, novelty and deployment readiness remain unproven. The [unstable Groundhog integration](PRESERVATION_RESULTS.md#groundhog-reproduction) was not rerun and supplies no performance comparison.

## Reproduce the saved results

Run from the repository root. The [raw archive](evidence/calibrate/raw.zip) contains every ledger, trace, interval record, manifest, settings probe, failure list, resource snapshot and the execution log. Fresh timings will vary. All [301 Linux tests](evidence/calibrate/linux-tests.log) passed. The host suite had 18 platform skips.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/calibrate/SHA256SUMS
python3 -B -m scripts.calibrate_inputs > "$tmp/cases.jsonl"
cmp "$tmp/cases.jsonl" evidence/calibrate/cases.jsonl
python3 -B -m zipfile -e evidence/calibrate/raw.zip "$tmp"
python3 -B -m scripts.calibrate_replay "$tmp/run-001" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/calibrate/replay.json
python3 -B -m scripts.calibrate_stats "$tmp/run-001" > "$tmp/summary.json"
cmp "$tmp/summary.json" evidence/calibrate/summary.json
python3 -B evidence/calibrate/check.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/calibrate/recount.json
python3 -B -m unittest discover -s tests -p 'test_calibrate.py'
```
