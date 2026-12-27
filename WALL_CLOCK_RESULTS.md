# Measuring a permission change while reports run

27 December 2026. A real Linux worker produced three synthetic reports. The store refused one mixed copy after a revocation. The driver regenerated it using only the still-authorized input. All three original successful acknowledgments met the control deadlines. The [170 Linux tests](evidence/wall-clock/linux-tests.log) passed, and replaying the archived SQLite ledger and timing observations reproduced the recorded classifications.

The [108-case comparison](BASELINE_RESULTS.md) ran separately. The [instrumentation control](cohortguard/wall_smoke.py) deliberately waited for a revocation before releasing the mixed copy. Its times cannot be used to rank policies. This run evaluated the measurement path.

## What the clocks showed

The shared controller and grant setup took 25.088 ms. Time zero follows setup and precedes the independent arrival and permission threads and worker startup. The worker was ready at 150.536 ms. Every timestamp below is relative to that origin.

| Offer | Scheduled arrival (ms) | Published to inbox (ms) | Observed at dispatch (ms) | Success acknowledged (ms) | Deadline (ms) |
|---|---:|---:|---:|---:|---:|
| A | 0 | 0.224 | 158.704 | 294.977 | 900 |
| B | 10 | 10.190 | 294.989 | 1164.711 | 1800 |
| C | 100 | 101.302 | 1164.716 | 1288.112 | 2100 |

A's revocation was due at 1000 ms. The permission thread invoked the transaction at 1005.120 ms and observed success at 1011.753 ms. The scheduling view received the change at 1011.759 ms. The effective change was bounded by invocation and successful return. The 11.753 ms from scheduled time to acknowledgment is an upper bound on the delay to effect in this run. It is not an exact commit timestamp.

The [ledger audit](evidence/wall-clock/results.json) reconstructed 18 events. A's effect at sequence 7 preceded the change at sequence 10. The worker had already seen A when it captured B. The test held that mixed copy from 429.125 ms until 1011.823 ms. Its release was refused, so the driver retired the worker, reset the fork child and regenerated B. The new copy contained only B and committed at sequence 15. C followed at sequence 18. The three grants each incurred one release charge.

The independent [replay checks](cohortguard/wall_smoke.py) join a revocation to its immutable generation, verify the original effect sequences, reconstruct the exposure sets and recompute the aggregate payloads. They check that the transaction clock readings fall within the matching call intervals. A later caller return cannot by itself change the order of two transactions.

## Why two completion counts are needed

A report can pass the actual ledger check while a scheduled change is still waiting to take effect. To keep such delays from earning extra credit, the [comparison rules](research/wall-clock-plan.md#outcomes-and-uncertainty) also count timely authorized acknowledgments strictly before the earliest planned revocation of **any captured origin**. This is a conservative metric. A call spanning the trigger is flagged separately because its acknowledgment does not identify the physical commit instant. The [integration test](tests/test_wall_smoke.py) delays a change until after a capture and shows a stored effect that is authorized yet earns no comparative credit.

When a report is still pending, only withdrawal of its required input can cancel it. The [injected-clock probes](evidence/wall-clock/probes.json) use two artificial dispatchers taking three and eight ticks. Both received six identical offers, including one at tick 6 during a change scheduled at 4 and in progress from 5 through 8. The faster dispatcher observed the new offer at 6 without learning the pending change. Both recorded a miss for a deadline of 4, uncertainty at 7, cancellation at 9 and a separate withdrawal before a later offer. All injected failures and the rejection remained visible. These probes create no stored effects. Separate tests check that different future events yield identical earlier views. This interface is for cooperative schedulers, with no isolation from code inspecting the broker itself.

## Resource accounting and limits

The [raw observations](evidence/wall-clock/observations.json) contain the cgroup v2 counts before setup and after worker and publisher shutdown. The container had one CPU quota, a 256 MiB memory limit and a limit of 64 tasks including threads. Group CPU from creation through the final sample was 876,750 µs, of which 628,323 µs fell between samples. The lifetime peak memory was 48,603,136 bytes (46.35 MiB). The reported input cache sizes were 4 MiB for one generation and 8 MiB for two. No throttling or out-of-memory event appeared in the interval.

The cumulative totals include interpreter startup and source enumeration. The interval includes common setup, timer threads, the worker, reset manager, controller, escrow, SQLite, the forced hold and shutdown. It excludes later verification, evidence serialization, final interpreter exit and host orchestration. The counters are sequential samples. A lifetime peak cannot establish when the peak occurred. One control establishes neither performance under memory pressure nor a production latency bound. No comparative speed, containment or novelty conclusion follows. See the [prior-art review](research/wall-clock-prior-art.md) and [Groundhog limitations](PRESERVATION_RESULTS.md#groundhog-reproduction).

## Reproduce

Use [implementation f5b2dd7](https://github.com/Abhishekpundir23/cohortguard-lab/commit/f5b2dd79fd56bfd85f0ec0fa36276ae6964d4cc4) with Python 3.12 and SQLite JSON functions. For the published run, extract the [control archive](evidence/wall-clock/control.zip) into a fresh directory in the checkout containing the evidence.

```sh
python3 -m zipfile -e evidence/wall-clock/control.zip work/wall-replay
python3 -B -m cohortguard.wall_smoke --verify work/wall-replay/run-001
```

The verifier checks the measured source hashes, replays the observations against the ledger and regenerates the two injected probes and 108 planned cases for equality. The [environment record](evidence/wall-clock/environment.json) includes source revision, artifact and test hashes, image ID and the exact Docker command template. For a new control run, substitute absolute repository and empty output paths in that template and use these commands in separate containers.

```sh
python -B -m unittest discover -s tests -v
python -B -m cohortguard.wall_smoke --output /out/run-001
```

The smoke command requires the recorded finite cgroup limits and a fresh output directory. It retains the partial trace and reports failure if the required control cannot be exercised. Real wakeup delays vary. The [runner verification](BASELINE_RUNNER_RESULTS.md) checked the three baseline policies against the [frozen plan](research/wall-clock-plan.md) before measurement.
