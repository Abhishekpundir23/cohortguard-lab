# When report writes overtake permission changes

29 December 2026. **Every requested withdrawal reached a scheduling view under FIFO.** With SQLite choosing the next writer, later service transactions passed 29 of 60 withdrawal requests, and 47 changes were never visible in a scheduling view. With explicit first-in, first-out (FIFO) handoff, there were no overtakes and no unseen changes.

**The performance comparison is inconclusive.** On unchanged workloads the 90th percentile of relative timing variation was 15.94% pooled, above the [preregistered 6% limit](research/writer-plan.md). We retained the slow cases and stopped at the development panel. None of the 128 reserved bursts was used. The observations show where work waited in this run. They cannot support a general speedup, a deployment claim or a policy ranking.

## The trade-off

We held the cost-aware report scheduler fixed. Earlier publication gave the scheduler more chances to see a change before dispatch, but also meant that more mixed copies needed full, target-only recomputation. The store checked current authority independently on each release. No unauthorized mutation was found in [replay](scripts/writer_audit.py) or the [independent recount](evidence/writer/recount.json).

| Measured result | SQLite arbitration | FIFO handoff |
|---|---:|---:|
| Cases / report offers | 48 / 288 | 48 / 288 |
| Requested changes | 60 | 60 |
| Changes overtaken by later service requests | 29 | 0 |
| Total overtakes | 132 | 0 |
| Changes never seen in a view | 47 | 0 |
| Changes published after the final store return | 47 | 0 |
| Changed cases with no visible update, out of 36 | 26 | 0 |
| Median trigger to publication | 44.55 ms | 7.84 ms |
| p90 trigger to publication | 62.10 ms | 10.59 ms |
| Median service elapsed time per case | 67.52 ms | 259.84 ms |
| Authorized releases | 286 | 276 |
| Pending targets canceled | 2 | 12 |
| Refused store attempts | 14 | 55 |
| Clean recoveries stored | 13 | 54 |
| Recoveries earning strict credit | 1 | 12 |
| Timely acknowledgments | 261 | 227 |
| All strict credits | 203 | 215 |
| Missed protected promises, out of 186 | 2 | 1 |

The [original live scoring rules](research/live-plan.md) distinguish three outcomes. The SQLite ledger decides whether release was permitted. Acknowledgment by the deadline counts as timely. Strict credit additionally requires acknowledgment **before** the scheduled withdrawal of any source in the released copy. A new clean epoch reads only the target. A request waiting for the writer does not retroactively revoke a previously authorized effect.

That distinction explains why the two delivery metrics move in different directions. Under SQLite arbitration 58 timely responses lost strict credit. Under FIFO 12 did. All canceled targets were B in histories requesting B's withdrawal. An original refusal can be followed by cancellation before its retry. Every offered ID ended either stored or canceled.

### Paired results

Match observations by burst and repeat, and changes by ordinal within that pair. FIFO published earlier on 52 requests and later on eight. The median paired difference was −38.35 ms, with p90 +0.25 ms. Across 48 pairs, 27 execution orders differed. FIFO gained 13 strict credits and lost one. It rescued two protected IDs and displaced one, all report E on burst 1 across different repeats. Eleven of the 13 gross gains occurred on bursts 2 and 10 combined. The numerical direction met the delivery and latency criteria, but the timing criterion failed.

| Burst | Requested changes | SQLite strict | FIFO strict | Difference | SQLite strict recoveries | FIFO strict recoveries |
|---:|---|---:|---:|---:|---:|---:|
| 0 | None | 36 | 36 | 0 | 0 | 0 |
| 1 | X | 22 | 23 | 1 | 0 | 0 |
| 2 | Y then X | 18 | 24 | 6 | 0 | 6 |
| 3 | Y then B | 24 | 24 | 0 | 0 | 0 |
| 4 | None | 36 | 36 | 0 | 0 | 0 |
| 5 | X | 30 | 30 | 0 | 0 | 0 |
| 9 | Y then X | 18 | 18 | 0 | 0 | 0 |
| 10 | Y then B | 19 | 24 | 5 | 1 | 6 |

Each burst contributes six repeats of six offers per mode. A fixed reference forecast promised 276 reports per mode. Of these, 186 had no requested withdrawal through their deadline across their original source sets. Neither scheduler saw that filter. The [full comparison](evidence/writer/summary.json) records rescued and displaced IDs, per-burst distributions and repeats.

## Where the requests waited

Durations below are milliseconds for the 60 changes per mode. A ticket records arrival under the admission lock. The native path admits it immediately. FIFO can reserve the next ticket before the selected thread wakes. Setup includes that wakeup and opening the connection. The exit interval includes the handoff after closing. The percentiles describe separate distributions and cannot be added to recover total latency.

| Grant stage | SQLite median | SQLite p90 | FIFO median | FIFO p90 |
|---|---:|---:|---:|---:|
| Trigger to invocation | 0.411 | 39.134 | 0.182 | 0.571 |
| Invocation to ticket | 0.005 | 0.007 | 0.005 | 0.011 |
| Ticket to admission | 0.000 | 0.000 | 3.047 | 5.901 |
| Admission to BEGIN | 0.413 | 1.454 | 0.146 | 0.186 |
| Inside BEGIN IMMEDIATE | 4.273 | 54.474 | 0.038 | 0.049 |
| Transaction body | 0.492 | 0.606 | 0.456 | 0.571 |
| Inside commit | 3.864 | 4.450 | 3.648 | 4.485 |
| Close | 0.051 | 0.068 | 0.047 | 0.092 |
| Close to caller return | 0.004 | 0.006 | 0.006 | 0.008 |
| Return to publication | 0.0007 | 0.0010 | 0.0006 | 0.0008 |
| Trigger to publication | 44.550 | 62.102 | 7.843 | 10.587 |

The [post hoc split by request order](evidence/writer/diagnostic.json) revealed two distinct waits.

- Among 36 first changes, the median time inside BEGIN IMMEDIATE was 53.81 ms with SQLite arbitration. Later service operations passed 27 first requests. With FIFO, the median admission wait was 3.23 ms and the median BEGIN call took 0.036 ms.
- The publisher waits for a response before invoking its next change. In 22 of 24 native two-change cases, the first update was still unpublished when the second came due. Median time from the second trigger to invocation was 38.76 ms. For FIFO the corresponding count was zero and the median was 0.109 ms.

[SQLite transactions](https://www.sqlite.org/lang_transaction.html) permit one writer at a time. BEGIN IMMEDIATE requests write access up front. The [busy timeout](https://sqlite.org/c3ref/busy_timeout.html) can involve multiple sleeps. Time within the BEGIN call includes SQLite execution, waiting and thread scheduling. We cannot separate these costs with this instrumentation. The native label describes SQLite arbitration inside the same container. Both modes use SQLite.

### Why withdrawal priority got no separate timing arm

The [gate](scripts/writer_gate.py) admits immediately on idle and assigns the next turn under the lock before waking a waiter. With two synchronous callers, an occupied turn leaves at most one other request waiting. FIFO and withdrawal priority therefore select the same request at every handoff for identical arrivals. The [state enumeration](evidence/writer/equivalence.json) checked all five reachable states and eight transitions. Replay also checked handoffs, and [a three-caller test](tests/test_writer.py) demonstrates the limit of the argument. With both a service request and a later withdrawal queued, the choices can differ.

Explicit FIFO and priority queues have long-standing precedents, including [Craig's work on queued locks](https://dada.cs.washington.edu/research/tr/1993/02/UW-CSE-93-02-02.pdf). We claim no invention for the queue. The research question is how to preserve legitimate work while enforcing the new grant state promptly.

## Why faster publication alone is insufficient

In the FIFO cases, just 12 of 54 clean recoveries met the strict timing rule. A [retrospective scan analysis](evidence/writer/diagnose.py) found that 19 reports had already reached their deadline when the store refused the original. For the remaining 23 misses, the actual scan alone took longer than the time remaining at refusal. The 42 missed scans consumed 7.03 seconds across the batch. A late report may still be useful. This calculation does not predict the scan time under another execution order.

The next test should determine whether a bounded amount of **independently computed clean work** can survive a change. Compare a single spare clean copy chosen before changes with reactive recovery, simple choices for the same budget and a source-isolated baseline. Charge preparation to the workload. Keep each immutable copy's actual origins and validate current authority even on reuse. The current fixture's extra X or Y read is incidental to the target aggregate. If a simple source-isolated worker can avoid that read for the same price, report that result before proposing a more complex mechanism.

## Evidence and limitations

- We committed the [protocol and registry](https://github.com/Abhishekpundir23/cohortguard-lab/commit/56f4c6e2840d79341dc4aa35a964235ce5889712) locally before timing. The [measured implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/590aa65f06bbfaf64de549737b2b723a5de34150) used the same eight previously studied bursts, six rotations per mode and two excluded warmups. Both modes were first three times per burst. All 98 cases completed once with no failures, exclusions beyond warmup or replacements. Each mode had overlapping service and change calls on all 36 changed cases.
- The report thread and a separate grant publisher shared a monotonic start and a fresh ledger per case. Each case retained eight 4 MiB payloads, private immutable captures and one clean retry per original. The initial work ran before time zero. Timed service included decisions, database operations, recovery and joining the publisher. Evidence writing and replay ran after service. All 1,031 measured and warmup transactions were reconciled with caller intervals, SQLite mutation order and observed grant dependencies. Refusals have no mutation. The experiment trusts its clock and caller records.
- Absolute deviations were measured relative to each burst and mode's six-run median elapsed time. Unchanged p90 was 13.98% for native, 15.94% for FIFO and 15.94% pooled. The changed p90 values were 318.73% and 14.78%, respectively, where the actual amount of recovery work can vary. There were only 12 unchanged cases per mode on a shared host.
- The Linux container had one CPU, 256 MiB and 64 tasks available. Its peak memory was 79,015,936 bytes, with six peak tasks, 74 throttled periods, 118.350 CPU seconds and no memory limit events. Counters include setup, warmups and verification. We used a Docker bind mount on the external workspace volume and started no other lab benchmark or test suite during timing.
- This is a synthetic report service in one process with logical worker epochs. It does not establish containment, production readiness or comparative performance against the [unstable Groundhog integration](PRESERVATION_RESULTS.md#groundhog-reproduction). Groundhog was not rerun. All [344 Linux tests](evidence/writer/linux-tests.log) passed. The host suite skipped 18 platform-specific cases.

## Reproduce the saved results

The [raw archive](evidence/writer/raw.zip) includes the case manifest, ledger, report trace and ticket timestamps for every case, the failure list, resource observations and execution log. The [scored rows](evidence/writer/rows.jsonl) record stage durations and per-report dispositions. The [commands and revisions](evidence/writer/environment.json) describe fresh measurements. Timings will vary.

Run from the repository root to reproduce the archive analysis.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/writer/SHA256SUMS
python3 -B -m scripts.writer_inputs > "$tmp/cases.jsonl"
cmp "$tmp/cases.jsonl" evidence/writer/cases.jsonl
python3 -B -m scripts.writer_gate > "$tmp/equivalence.json"
cmp "$tmp/equivalence.json" evidence/writer/equivalence.json
python3 -B -m zipfile -e evidence/writer/raw.zip "$tmp"
python3 -B -m scripts.writer_replay "$tmp/run-001" --rows > "$tmp/rows.jsonl"
cmp "$tmp/rows.jsonl" evidence/writer/rows.jsonl
python3 -B -m scripts.writer_replay "$tmp/run-001" > "$tmp/summary.json"
cmp "$tmp/summary.json" evidence/writer/summary.json
python3 -B evidence/writer/check.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/writer/recount.json
python3 -B evidence/writer/diagnose.py > "$tmp/diagnostic.json"
cmp "$tmp/diagnostic.json" evidence/writer/diagnostic.json
python3 -B -m unittest discover -s tests -p 'test_writer*.py'
```
