# When does recovery still meet a deadline?

27 December 2026. **Only four of 39 clean retries earned credit.** Thirty delivered authorized reports late. In five more, the report's own permission changed during recovery and the store refused it. The service can often recover the content. By the time it learns that recovery is necessary, there may be too little time left.

All **108** [preregistered cases](research/wall-clock-plan.md) ran once. The independent ledger check reconciled **670 authorized insertions** with 864 admitted offers. Of the 310 timely acknowledgments, 305 also preceded every scheduled withdrawal affecting the captured inputs. No stored report followed a ledger revocation of one of its origins. The [206 Linux tests](evidence/wall-clock-matrix/linux-tests.log) passed separately.

## Which baseline delivered the most timely reports?

Each policy received 288 offers in 36 cases. **Confirmed** requires an authorized release and its original acknowledgment at or before the task deadline. **Credited** also requires the acknowledgment to precede the earliest scheduled withdrawal of any captured origin, strictly. Every offer stays in the denominator. A late report reached storage. A miss in the table had no stored effect.

| Policy | Stored | Confirmed | Credited | Late | Missed | Canceled | Withdrawn before arrival |
|---|---:|---:|---:|---:|---:|---:|---:|
| Reactive FIFO | 223 | 95 | 95 (33.0%) | 128 | 5 | 36 | 24 |
| Source affinity | 227 | 93 | 92 (31.9%) | 134 | 4 | 33 | 24 |
| Earliest deadline first (EDF) | 220 | 122 | 118 (41.0%) | 98 | 2 | 42 | 24 |

There were zero unknown acknowledgments, uncertain pending outcomes, disputed releases, execution failures or missing cases. A pending report was canceled if its required withdrawal had returned before its deadline. The earlier withdrawal category takes precedence if it returned before nominal arrival. The 11 unstored misses were all B reports. The [per-source table](evidence/wall-clock-matrix/tables/sources.csv) preserves these distinctions. All 72 C reports per policy reached storage. Only 7, 6 and 22 respectively earned credit even though C itself was never withdrawn.

### Paired results

Each block fixes the engine, order, withdrawal schedule and repetition. Policy order rotates by repetition. The sign is the first policy's credited count minus the second's within that block. All three comparisons have 36 complete pairs, with no exclusions. See [individual differences for both scores](evidence/wall-clock-matrix/tables/pairs.csv) and [all splits](evidence/wall-clock-matrix/tables/comparisons.csv).

| Comparison | Wins | Ties | Losses | Sum of differences |
|---|---:|---:|---:|---:|
| Reactive minus affinity | 9 | 12 | 15 | +3 |
| Reactive minus EDF | 3 | 13 | 20 | −23 |
| Affinity minus EDF | 10 | 8 | 18 | −26 |

The first row illustrates why totals and wins answer different questions. Reactive won fewer blocks than affinity, yet finished three credits ahead overall.

| Slice | Offers per policy | Reactive | Affinity | EDF |
|---|---:|---:|---:|---:|
| Fresh process | 144 | 47 | 41 | 64 |
| Warm fork | 144 | 48 | 51 | 54 |
| Clustered AABBCCAB | 144 | 52 | 52 | 65 |
| Interleaved ABCABCAB | 144 | 43 | 40 | 53 |
| No change | 96 | 49 | 34 | 59 |
| Withdraw A at 330 ms | 96 | 24 | 30 | 32 |
| Withdraw A at 330 ms and B at 620 ms | 96 | 22 | 28 | 27 |

These are overlapping views of [the same cases](evidence/wall-clock-matrix/tables/outcomes.csv). **Of EDF's 26 extra credits over affinity, 25 came from unchanged grants.** Across both profiles with a change, EDF earned 59 of 192, affinity 58 and reactive 46. With two changes affinity beat EDF in five blocks, tied in four and lost in three. The three repeats of fixed traces support a descriptive comparison only. EDF shared workers and affinity used FIFO. A crossed EDF plus affinity control is needed to separate task order from placement when comparing those two arms.

## Why retries lost time

All arms could regenerate once after denial due solely to a different, revoked input. The clean attempt used the same slot, a new artifact and the original effect ID. The authority gate still checked every read and release. No retry earned a second effect.

| Policy | Attempts | Stored after retry | Credited | Stored late | Own grant withdrawn during retry |
|---|---:|---:|---:|---:|---:|
| Reactive | 23 | 20 | 1 | 19 | 3 |
| Affinity | 0 | 0 | 0 | 0 | 0 |
| EDF | 16 | 14 | 3 | 11 | 2 |

The [offer traces](evidence/wall-clock-matrix/tables/offers.csv) show nine of the 30 late recoveries were already past deadline when the first denial returned. The remaining 21 still had time then. The median retry took 169.91 ms from its first operation through its final reply. All four credited repairs ran on warm fork and targeted B. None of 15 attempts for C earned credit. These are observations of selected repairs, with no counterfactual for the same dispatch.

A broader issue precedes recovery. **225 of 360 late deliveries** were already overdue when the scheduler took the view that selected them. This count compares `view_ns` with `deadline_ns` for late offers. The plan required completing late work. A mechanism that only accelerates clean retries has limited reach on this trace.

## Authority and time

The [independent SQLite check](evidence/wall-clock-matrix/cross_check.py) reconstructed exposures from reads and epochs, checked the captured origins against those exposures, matched effects to escrow bytes and original replies, and reconciled grant charges. It imports no prototype modules. Its [totals](evidence/wall-clock-matrix/cross_check.json) agree with the [batch summary](evidence/wall-clock-matrix/summary.json). Among all stored reports, 149 had at least one origin revoked later. Judging them by final permission state would misclassify those earlier insertions.

Six authorized acknowledgments reached or crossed a scheduled withdrawal. In the first three rows the release call spanned that boundary. The samples cannot locate the physical commit within that interval. The last three calls began after the scheduled time. All six precede the relevant revocation by ledger sequence. The one late acknowledgment already failed the deadline rule.

| Case | Policy | Task | Origins | Release call, ms | Trigger, ms | Timely |
|---|---|---|---|---:|---:|---|
| 005 | EDF | r3 | AB | 324.029–330.145 | 330 | yes |
| 008 | EDF | r3 | AB | 327.212–333.820 | 330 | yes |
| 034 | Affinity | r4 | B | 615.666–622.142 | 620 | yes |
| 079 | Reactive | r2 | B | 625.948–633.991 | 620 | no |
| 084 | EDF | r2 | AC | 337.341–345.797 | 330 | yes |
| 093 | EDF | r2 | AB | 333.894–342.599 | 330 | yes |

The [108 withdrawal observations](evidence/wall-clock-matrix/tables/changes.csv) include scheduled time, invocation, return, publication and sequence. Median invocation lag was 1.47 ms and maximum lag was 10.10 ms. Median return lag was 8.19 ms and maximum lag was 45.08 ms. Arrival dispatch lag reached 10.14 ms. Deadlines remained anchored to nominal arrival.

## Cost and limits

Each fresh Linux arm64 container ran with one CPU quota, 256 MiB of memory, 64 tasks and a 60-second host watchdog. The workers retained 4 MiB per distinct input generation. All arms had identical grants, two lazy worker slots, one active scan, immutable escrow, independent arrivals and revocations, the same release gate and the same repair opportunity. The [six five-offer controls](BASELINE_RUNNER_RESULTS.md) are separate. No case was retried or replaced.

| Policy | Median service, ms | Median group CPU, ms | Largest group peak, MiB | Median policy time per case, ms | Resets |
|---|---:|---:|---:|---:|---:|
| Reactive | 964.47 | 986.55 | 67.09 | 0.124 | 25 |
| Affinity | 991.19 | 1002.92 | 63.19 | 0.123 | 78 |
| EDF | 892.00 | 937.71 | 71.18 | 0.122 | 16 |

[Case costs](evidence/wall-clock-matrix/tables/cases.csv) include every selection and operation total. Service runs from after grant setup through worker shutdown, including synchronous journal writes. Setup ranged from 17.44 to 334.46 ms. Group CPU includes startup through the end sample. The interval counter recorded throttling in 47 cases. No memory-limit event, OOM, timeout or cleanup failure was recorded. Peaks stayed far below the memory limit.

The longest case, `matrix-083`, took 6.814 seconds and earned two credits. Multiple database operations each took over 300 ms. The cause is unresolved. The case remains in all comparisons. Host orchestration, post-run audit and final serialization are outside service latency.

## Replay without Docker

The [runner source](https://github.com/Abhishekpundir23/cohortguard-lab/commit/267a4cc9ff06305438d70868f6e412c77a24f3e1) was unchanged at [measurement](https://github.com/Abhishekpundir23/cohortguard-lab/commit/756ab94a53f7ed08a5c8dbdc16eed15afcf13fe6). The [analysis revision](https://github.com/Abhishekpundir23/cohortguard-lab/commit/1d116701c2e66a0ca92560c1c874118e95fdf634) added no changes to the measured modules. The [environment record](evidence/wall-clock-matrix/environment.json) includes hashes, image and commands. The [raw archive](evidence/wall-clock-matrix/raw.zip) retains all 108 ledgers, journals, observations, host records, scores and logs. Its [manifest](evidence/wall-clock-matrix/manifest.json) matches the frozen cases.

Use Python 3.12 with SQLite JSON support at the publication revision and a fresh output directory. The analysis command replays all cases again before writing the tables. The saved summary matched both the original command output and the verification output byte for byte.

```sh
set -e
d=evidence/wall-clock-matrix
out=$(mktemp -d)
python3 -B -m zipfile -e "$d/raw.zip" "$out"
python3 -B -m scripts.baseline_batch --verify "$out/run-001" > "$out/replay.json"
cmp "$out/replay.json" "$d/summary.json"
python3 -B -m scripts.baseline_analysis "$out/run-001" "$out/tables"
diff -r "$d/tables" "$out/tables"
python3 -B "$d/cross_check.py" "$out/run-001" > "$out/check.json"
cmp "$out/check.json" "$d/cross_check.json"
python3 -B -m unittest discover -s tests -v
```

This experiment measured three baselines, with real processes and synthetic reports. It tested no new candidate, production containment or AI attack resistance. [Groundhog's integration remains unresolved](PRESERVATION_RESULTS.md#groundhog-reproduction). There is no comparative Groundhog timing. The [next experiment](NEXT_WORK.md#active-milestone) asks whether an online placement decision can preserve timely work beyond simple scheduling controls.
