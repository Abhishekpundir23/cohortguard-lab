# How much does ledger location affect report timing?

**The Docker volume was faster in all 72 matched pairs. Only the bind mount passed the predeclared repeatability test.** Those findings can coexist. The volume’s absolute timing deviations were smaller, but its median service times were also much shorter. A deviation of about 1 ms was nearly 10% of its median in the shared-data withdrawal case.

Both locations delivered **288 of 288 authorized reports on time** and withheld all 144 reports without a legal route. Every matched pair had the same grant decisions, recorded origins, handoffs, private report bytes and store effects. This calibrates one synthetic workload on one machine. There was no difference in useful reports delivered, and the experiment introduced no new authorization mechanism.

## What varied

The [handoff trial](HANDOFF_RESULTS.md) spent about 89% of measured request time inside SQLite commit calls. [Docker Desktop’s file-sharing guidance](https://docs.docker.com/desktop/settings-and-maintenance/settings/) recommends keeping databases in the Linux VM. This motivated a [frozen comparison](research/storage-plan.md) between the existing host bind mount and a new, empty, Docker-managed local volume. The guest reported different device numbers and filesystem names, `fakeowner` and `ext4`, respectively.

One [offline container](scripts/storage_run.py) served all [144 requests](evidence/storage/cases.jsonl). Each of three histories ran 24 times per location. Pairs were adjacent, each location went first 12 times per history, and the order of histories rotated through all six permutations four times. The trial kept every observation including the first. Trace files went to the same bind mount after each request. Volume ledgers stayed on the volume until all timing ended.

The [fixture](scripts/storage_fixture.py) reused the Park broker, three-grant observations, FIFO writer admission, independent publisher thread, immutable escrow and release check from the previous study. One queue retained 36 MiB of synthetic customer detail and certified summaries. A went first, followed by the other five customers in deadline order. A pending notice could withhold an input. It could never grant access.

- **Unchanged** used all six summaries.
- **VX withdrawn** announced a withdrawal during A’s observation. The broker withheld A’s summary and used fresh epochs with detailed data for A, C and D. Each location delivered 72 detailed and 72 summary reports in this history.
- **DATA withdrawn** removed a shared grant required by both routes. Each location withheld all 144 reports in this history. This measures the time to resolve a denial, with no delivery credit.

## Timing and repeatability

| History | Median bind / volume, ms | P90 bind / volume, ms | P90 variation bind / volume | P90 absolute deviation bind / volume, ms |
|---|---:|---:|---:|---:|
| Unchanged | 161.82 / 23.15 | 165.48 / 23.74 | 2.26% / 8.26% | 3.66 / 1.91 |
| VX withdrawn | 231.92 / 60.44 | 239.10 / 61.51 | 3.10% / 3.09% | 7.18 / 1.87 |
| DATA withdrawn | 67.78 / 10.46 | 70.23 / 11.06 | 3.61% / 9.89% | 2.45 / 1.04 |

The service clock begins immediately before starting A and ends after the final reply. P90 is rank 22 of 24 ordered values. For variation, rank the absolute distances from each history and path’s median, then divide by that median. The [registered rule](research/storage-plan.md) requires at most 6% in **all three histories**. The table rounds the original fractions. The replay rounds up to whole parts per million for the gate. The [absolute deviations](evidence/storage/diagnostic.json) are additional diagnostics. They do not change the rule.

| History | First bind / volume, ms | Median paired difference, ms | Bind first, ms | Volume first, ms |
|---|---:|---:|---:|---:|
| Unchanged | 176.28 / 21.83 | 138.45 | 138.63 | 137.67 |
| VX withdrawn | 262.35 / 70.36 | 171.88 | 171.96 | 171.80 |
| DATA withdrawn | 77.31 / 15.54 | 57.44 | 56.73 | 57.80 |

The last three columns take the median of bind time minus volume time within matched pairs, overall and split by execution order. In the withdrawal that required recovery, the p90 from notice admission through withdrawal commit was 9.00 ms on the bind mount and 1.63 ms on the volume. These are scripted barriers. They give no estimate of publication latency in a live service.

### Where the time went

| Total over 72 requests per location | Bind | Volume |
|---|---:|---:|
| Service wall time, s | 11.173 | 2.296 |
| Inside SQLite commit calls, s | 8.656 | 1.232 |
| Writer acquisition completed through execution, s | 1.301 | 0.216 |
| Remaining service time, s | 1.215 | 0.848 |
| Process CPU, s | 1.521 | 1.159 |
| Setup including initial grants, s | 3.834 | 0.749 |
| Final ledger bytes | 7,471,104 | 7,471,104 |

The commit intervals account for 83.6% of the total wall-time difference. Execution includes the configuration probes, which took 194 ms on the bind mount and 99 ms on the volume in aggregate. Remaining time includes opening and closing connections, waiting to acquire the writer, computation and scheduling. CPU time overlaps these stages. Setup and the eleven initial grant transactions are outside the service totals.

The [SQLite commit protocol](https://www.sqlite.org/atomiccommit.html) includes multiple operations. These measurements cannot attribute the delays to a particular flush, filesystem layer or physical device. In all 6,768 connection samples including schema creation, [journal mode](https://www.sqlite.org/pragma.html#pragma_journal_mode) was DELETE, [synchronous](https://www.sqlite.org/pragma.html#pragma_synchronous) was FULL (2), page size was 4,096 bytes and foreign keys were enabled. Matching settings do not establish identical power-loss durability. No crash or power interruption was tested.

## What the timing means for preservation

A customer earns a credit only if its own successful store reply arrives by the original 252–340 ms deadline. The smallest remaining margin was **63.834 ms** for D on the bind path after VX withdrawal in case 137. D’s reply arrived at 276.166 ms against a 340 ms deadline. On the volume the smallest margin was 233.287 ms for F in case 090. No paired customer gained or lost a timely result. With this much margin, additional speed had no effect on the deadline count.

Use the bind path as a control for the next experiment and recheck its variation each time. The previous run had much higher variation, and this single batch cannot establish long-term stability. The next question is whether the broker can serve another authorized customer while A’s withdrawal is unresolved, with no loss of timely work under either settlement outcome. These synthetic in-process reports do not establish worker containment, production performance or protection against AI-driven attacks. The earlier Groundhog integration failures remain unresolved.

## Evidence and reproduction

The container ran with a one-CPU quota, 256 MiB memory and a 64-task limit. The cgroup peaked at 82.68 MiB and six tasks with zero memory-limit events. Input preparation and certification took 0.205 s outside service. After measurement, copying and checking the closed ledgers took 0.239 s. The host verified all 144 sizes and digests, replayed each authority history and checked SQLite integrity before removing the disposable container and its anonymous volume.

[Replay](evidence/storage/replay.json) retained [per-case observations](evidence/storage/rows.jsonl), including all outliers. The [independent recount](evidence/storage/check.py) read the [archived ledgers and replies](evidence/storage/raw.zip) directly. Its [totals and variation](evidence/storage/recount.json) matched. All [423 Linux tests](evidence/storage/linux-tests.log) passed. The [host suite](evidence/storage/host-tests.log) reported 423 tests with 18 skips and no failures.

The [environment record](evidence/storage/environment.json) includes the [plan revision](https://github.com/Abhishekpundir23/cohortguard-lab/commit/78abad5a40ba1bcbebe9b15870ff19345cb0dde8), [implementation revision](https://github.com/Abhishekpundir23/cohortguard-lab/commit/6c9d9df1407e901fbc42bfd9539dce71a1c912a7), image, mount arguments and fresh-run commands. Verify the recorded results from the repository root with Python 3.12 as follows. New measurements will have different clocks.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/storage/SHA256SUMS
python3 -B -m scripts.storage_inputs > "$tmp/cases.jsonl"
cmp "$tmp/cases.jsonl" evidence/storage/cases.jsonl
python3 -B -m zipfile -e evidence/storage/raw.zip "$tmp"
python3 -B -m scripts.storage_replay "$tmp/run-001" --rows "$tmp/rows.jsonl" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/storage/replay.json
cmp "$tmp/rows.jsonl" evidence/storage/rows.jsonl
python3 -B evidence/storage/check.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/storage/recount.json
python3 -B - <<'PY'
import json
from pathlib import Path
base=Path("evidence/storage")
full=json.loads((base/"replay.json").read_text())
other=json.loads((base/"recount.json").read_text())
if other!={k:full[k] for k in ("totals","variation_ppm")}:
    raise ValueError("recount mismatch")
print("Independent recount matched")
PY
python3 -B evidence/storage/diagnose.py > "$tmp/diagnostic.json"
cmp "$tmp/diagnostic.json" evidence/storage/diagnostic.json
python3 -B -m unittest discover -s tests -p 'test_storage*.py'
```
