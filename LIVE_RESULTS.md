# What reached the scheduler during live grant changes?

29 December 2026. **The live trial was inconclusive.** Across 50 cases with unchanged permissions, the 90th percentile of relative timing deviation reached **12.52%**, exceeding the [registered 6% limit](research/live-plan.md). We stopped after the development panel. The 128 reserved bursts remain unused.

The reserve made **zero different selections in 1,265 dispatch views** when compared with its control on identical information. More importantly, in **102 of 150 cases with a scheduled change**, no dispatch view ever showed a withdrawal. A scheduler cannot adapt to an update it has yet to see. The next experiment should examine how the broker orders grant changes and store operations.

All 205 cases finished on the first attempt, including five excluded warmups. [Independent replay](scripts/live_replay.py) and a [separate recount](evidence/live/recount.json) verified 1,197 authorized effects among 1,200 measured offers. No release after an applicable ledger withdrawal was observed. All 68 refused original releases were successfully regenerated and stored, but only **four** of those clean recoveries earned strict deadline credit. Three pending reports were canceled. The new mechanism has no demonstrated preservation benefit.

## What ran

The [precommitted protocol](https://github.com/Abhishekpundir23/cohortguard-lab/commit/0c7443e39c21618ad3ff54a912e75fe41f448e22) fixed the [205 cases](evidence/live/cases.jsonl), [calibrated costs](scripts/live_inputs.py), five dispatch rules, credit conditions and 6% repeatability threshold. The eight bursts are previously scored development inputs. None of the 128 reserved bursts entered this experiment.

Each of six reports depended on its own synthetic source. Four additionally read X or Y in their initial epoch. Before starting the timer, the broker captured each report in private escrow and retired its worker. Each case retained eight real 4 MiB payloads. A retry used only the target in a new logical epoch, scanned its payload one to three times, captured another private copy and attempted a release. A withdrawal before the retry read could also stop the scan. The report store rechecked the full origin set against current grants for every effect. The optimizer had no authority to grant a release.

One thread served reports serially. A second thread requested changes on a fixed schedule from a common monotonic start. The histories were unchanged, X withdrawn at 12 ms, Y at 3 ms then X at 24 ms, and Y at 3 ms then B at 24 ms. The scheduler saw completed publications through a locked inbox. The store could apply a withdrawal before that view changed. The [ledger verifier](scripts/live_ledger.py) used SQLite mutation order and call intervals to check each effect. Denials have caller observations without corresponding mutations. The verifier checks whether those observations are consistent with the ledger. The clock and recorder are trusted.

Five excluded warmups were followed by five rotations on each burst, placing every rule in each position once. The service timer included initialization, decisions, logging, store work, retry work and waiting for the publisher. Preparation, evidence export and independent replay ran outside each service interval. No artificial service delay was injected. Both threads belonged to a single Python process in a fresh Linux container with a one-CPU quota, 256 MiB and a 64-task limit. SQLite used the same Docker bind mount as in [calibration](CALIBRATION_RESULTS.md). No other lab benchmark or test suite overlapped the measurements. Host activity was uncontrolled.

## What counts as delivery

Deadlines were fixed from the original workload labels and measured component medians. These are synthetic targets. A reference schedule made promises before any change. A promise was scored if its original sources had no requested withdrawal through its deadline. That list stayed fixed across policies.

An authorized acknowledgment by the deadline counts as timely. **Strict credit** also requires the reply to precede every requested withdrawal affecting the released copy. This removes any timing advantage from a delayed grant change. A clean retry no longer depends on X or Y. The distinction preserves legitimate historical effects even if a source was later withdrawn. A store call that spans a trigger does not reveal the exact instant at which its transaction took effect.

## What the reserve changes

The priced control first finds the largest feasible set of live promises using a Moore–Hodgson scan. It adds as many optional reports as fit in deadline order. The reserve rule uses the same search and tie order. At each required completion, it sets aside the largest single difference between p90 and median cost among operations through that point, capped by the slack the promise had before optional work. The allowance can be 0.560 ms for an original store or 9.718 ms for a three-pass rebuild. The scheduler revisits its decision after each action.

The three other controls use the same cost estimates and release rules. One serves live promises first. One requires all live promises and falls back to the earliest when they cannot fit. Rolling Moore–Hodgson drops a longest report when a prefix would be late, without protecting promised IDs. Dropping affects the forecast alone. All arms continue authorized late work.

### Relationship to earlier work

[Moore–Hodgson](https://arxiv.org/abs/2104.06210) solves the classical single-machine problem for counting late jobs under fixed processing times. [Bertsimas and Sim](https://www.mit.edu/~dbertsim/papers/Robust%20Optimization/The%20price%20of%20Robustness.pdf) formalized a budget on how many uncertain terms can deviate. [Single-machine robust scheduling](https://doi.org/10.1016/j.orl.2023.01.007) and [Goldberg and Shabtay](https://arxiv.org/abs/2602.02748) already study uncertain durations and tardy jobs. Taking the largest deviation in a prefix has a direct precedent in a budget of one. The specific question here is whether capping that allowance at a promised report's slack helps when revocation can turn a short release into an expensive clean retry. A measured percentile is not a worst-case bound. Neither novelty nor a probabilistic deadline guarantee follows.

## Observations

Each rule served 240 offers in 40 cases, including 155 protected promises. The five warmups added 30 successful effects that are excluded throughout. The table reports observations under variable service times. The noise limit rules out ranking policies.

| Rule | Stored | Timely | Strict | Protected misses | Refused | Strict recoveries | Canceled | Median elapsed (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Reserve | 239 | 210 | 167 | 4 | 15 | 1 | 1 | 67.76 |
| Priced control | 240 | 216 | 170 | 0 | 14 | 0 | 0 | 67.57 |
| Live promises first | 239 | 216 | 167 | 3 | 9 | 1 | 1 | 66.89 |
| Earlier commitment rule | 239 | 214 | 172 | 0 | 17 | 2 | 1 | 67.95 |
| Rolling Moore–Hodgson | 240 | 216 | 170 | 0 | 13 | 0 | 0 | 67.14 |

Of 1,072 timely acknowledgments, 226 arrived at or after a requested withdrawal of one of their origins. These received no strict credit. In total 71 store calls crossed a relevant scheduled trigger, including 51 successes. The [per-burst results](evidence/live/summary.json) list the promised IDs and the exclusions fixed by the scheduled changes.

### Paired comparison

Each of 40 pairs matches the burst and repeat. Rescued and displaced counts refer to protected IDs only. Gains and losses cover all strict credits. Differences are reserve minus the named control.

| Control | Different orders | Rescued | Displaced | Strict gains | Strict losses | Net |
|---|---:|---:|---:|---:|---:|---:|
| Priced control | 2 | 0 | 4 | 1 | 4 | -3 |
| Live promises first | 8 | 3 | 4 | 5 | 5 | 0 |
| Earlier commitment rule | 4 | 0 | 4 | 0 | 5 | -5 |
| Rolling Moore–Hodgson | 5 | 0 | 4 | 1 | 4 | -3 |

The reserve did not meet the criterion of fewer protected misses without losing strict credits. The [order diagnostic](evidence/live/publication.json) showed that the 38 same-order reserve and priced pairs also had identical credited IDs. The remaining two pairs explain the entire observed difference.

- **Burst 3, repeat 4.** Case 200 lost A, C, D and F compared with case 201. Its second dispatch view arrived at 83.84 ms versus 9.16 ms for the control. Neither rule saw a withdrawal during dispatch. The reserve case took 1,166.11 ms overall. We kept this slow case.
- **Burst 10, repeat 2.** Case 114 saw Y withdrawn by its third view, later canceled B and recovered E in time. Case 110 never saw the change while dispatching. This accounts for the extra strict credit outside the protected list.

Those are differences between separate executions. Replaying each actual queue, inbox and timestamp through both rules produced the same next action every time. A [synthetic boundary test](tests/test_live_policy.py) shows that the rules can disagree when a one-pass retry would use the last available slack. It does not establish that those states occur often.

### Publication delay

There were 250 scheduled changes. Of these, 156 controller calls overlapped a service operation, with at least one overlap in every changed case. Yet 196 updates reached the inbox after the final store call returned, and 198 were absent from every view. The distinction matters when the last dispatch precedes completion of a long action. The following [post hoc breakdown](evidence/live/publication.py) measures intervals separately. Percentiles of different intervals cannot be added to recover a total percentile.

| Interval | Median (ms) | p90 (ms) | Maximum (ms) |
|---|---:|---:|---:|
| Scheduled trigger to invocation | 0.492 | 40.295 | 1,132.270 |
| Invocation to successful return | 5.658 | 61.878 | 1,153.085 |
| Return to scheduler inbox | 0.0011 | 0.0023 | 0.0334 |
| Scheduled trigger to inbox | 44.164 | 62.726 | 1,153.245 |

The publisher processes requests in schedule order. A slow first change can delay invocation of the second. The [controller](cohortguard/core.py) opens a write transaction for each mutation. [SQLite permits a single writer](https://www.sqlite.org/lang_transaction.html), so a report transaction can compete with a withdrawal. The observations do not separate lock acquisition, disk operations and thread scheduling. They cannot establish which caused the delay.

### Repeatability and limits

Each deviation is the absolute difference from that burst and rule's five-run median service time divided by that median. Unchanged cases had median deviation 2.47%, p90 12.52% and maximum 51.19%. Changed cases had median deviation 1.26% and p90 71.98%. These include differences in actual work as changes reached different views. No samples were replaced. The pilot's missing cost class had 303 successful original releases labeled 2 in this run. The label played no role in the scheduler.

The batch used 233.113 CPU seconds including preparation and post-service verification. Cgroup peak memory was 78,823,424 bytes, peak tasks six, with 114 throttled periods and zero recorded memory limit or out-of-memory events. The honest synthetic worker and logical epoch changes provide no demonstration of process containment, resilience under memory pressure or deployment readiness. The [unstable Groundhog integration](PRESERVATION_RESULTS.md#groundhog-reproduction) remains separate. No Groundhog run or speed comparison was made here.

The [implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/0a3e315e9610416be2d0ae5136c2a579409c7648) passed [328 Linux tests](evidence/live/linux-tests.log), including 27 new tests. The host suite skipped 18 platform tests. The first focused test run used a SQLite row representation incompatible with the tuple-based auditor in one injected test. We corrected that test connection and repeated the checks. No measured source or case changed. Deterministic checks include delayed inbox visibility, withdrawal during a scan, denial before the retry read, deadline and trigger ties, and 4,600 synthetic dispatch comparisons with a separate oracle.

## Next experiment

Use the eight development bursts to compare the current concurrent writers with a broker that orders pending operations before beginning the next transaction. First measure waiting for the writer separately from execution and commit. Compare a FIFO queue with a queue that takes already-requested grant changes first. Keep the policy, deadlines, change schedule and authority gate fixed. Measure both update lag and strict deliveries to detect any gains purchased by withholding service. Keep the noise limit and leave the reserved trial closed.

## Reproduce

[Raw evidence](evidence/live/raw.zip) includes ledgers, traces, the ordered manifest, failure list, cgroup observations and execution log. [Per-case scores](evidence/live/rows.jsonl) retain all report IDs as zero-based indexes, with uppercase A–F for originals and lowercase for retries in the order field. [Full results](evidence/live/summary.json) include per-burst counts, exact IDs rescued and displaced and timing distributions. The [standalone recount](evidence/live/check.py) reads the recorded effects, source sets and acknowledgment times independently. See [environment and commands](evidence/live/environment.json) for a fresh run. New timings will vary.

Run the following from the repository root to reproduce the archived results.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/live/SHA256SUMS
python3 -B -m scripts.live_inputs > "$tmp/cases.jsonl"
cmp "$tmp/cases.jsonl" evidence/live/cases.jsonl
python3 -B -m zipfile -e evidence/live/raw.zip "$tmp"
python3 -B -m scripts.live_replay "$tmp/run-001" --rows > "$tmp/rows.jsonl"
cmp "$tmp/rows.jsonl" evidence/live/rows.jsonl
python3 -B -m scripts.live_replay "$tmp/run-001" > "$tmp/summary.json"
cmp "$tmp/summary.json" evidence/live/summary.json
python3 -B evidence/live/check.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/live/recount.json
python3 -B -m unittest discover -s tests -p 'test_live*.py'
```
