# CohortGuard research laboratory

A running prototype for one server workload: exporting synthetic customer reports from an untrusted worker to a controlled local report store.

**Status:** experimental enforcement and comparison apparatus. The first release rule is equivalent to conventional conservative information-flow control; it is not a demonstrated new firewall. The invention goal remains open. See [research findings](RESEARCH.md) and [measured results](RESULTS.md).

The [pause analysis](PAUSE_RESULTS.md) found that delaying one report could restore at most three of Guard’s ten lost deadlines in a fixed-duration replay. Resuming after the first later reply restored none. In a separate logical-clock check, seven reorderings preserved all 42 original effects. Withdrawing each paused customer’s grant withheld those seven reports and preserved the other 35. [All 443 Linux tests passed](evidence/pause/linux-tests.log). Actual deadline recovery remains unmeasured.

The [pending withdrawal trial](PENDING_RESULTS.md) measured 350 requests. Guard completed 100 independent replies by the time a matching notice settled. It delivered 377 of 410 authorized reports on time against 315 for strict waiting, gaining 72 timely replies and losing 10. Each rule released all 410 authorized reports and withheld 10. All five exceeded the 6% timing limit. An exploratory greedy rule beat the subset search by 497 timely replies in the model. It has no measured Linux result yet. All [433 Linux tests](evidence/pending/linux-tests.log) passed.

The [ledger storage experiment](STORAGE_RESULTS.md) held report authorization fixed across 72 matched pairs. The Docker volume completed every pair faster. Only the bind mount passed the 6% relative timing threshold in all three histories. Each path delivered all 288 authorized reports on time and withheld 144. The closest reply still had 63.83 ms left. All [423 Linux tests](evidence/storage/linux-tests.log) passed.

The [input handoff study](HANDOFF_RESULTS.md) compared 216 Linux requests. Waiting for pending withdrawals and canceling immediately each prevented 36 handoffs that would have produced refused reports. Waiting avoided six restarts after aborted withdrawals, but simple waiting predicted every decision tested. Each arm delivered all 372 authorized reports and blocked 60. Waiting delivered 334 on time versus 339 for each measured baseline. All [415 Linux tests](evidence/handoff/linux-tests.log) passed. Timing variation exceeded 43%.

The [atomic observation trial](READSET_RESULTS.md) checked a report’s three source grants together and kept all three audit records. Across 256 Linux requests, each arm delivered all 640 authorized reports and blocked 128. The new path gained 153 primary deadline hits and lost 12. Timing variation exceeded the 6% limit, so the change stays opt-in. In 30 separate withdrawal cases, neither arm released a report. Atomic observation produced three more private captures. All [403 Linux tests](evidence/readset/linux-tests.log) passed.

The [calibrated planning study](PRICED_RESULTS.md) checked every delay at which a report’s deadline status could change under three price scenarios. The simpler seven-choice search led the model. In 600 measured Linux cases, all 3,120 authorized reports were stored and 480 remained blocked. The new rule switched sources only four times. Those switches gained no timely deliveries. Timing variation exceeded 25%, so no speed advantage is established. All [389 Linux tests](evidence/priced/linux-tests.log) passed.

The [equivalent report study](ROUTE_RESULTS.md) let a customer report use either detailed rows or certified partition totals. In 168 Linux cases all 816 authorized reports reached the store and 192 stayed blocked. The full search gained 33 timely reports in the primary model. A later seven-choice comparison gained 31. Charging the full search its observed planning time reversed its modeled advantage. Both frozen Linux queues selected the same routes as reactive recovery and timing variation exceeded the 6% limit. All [379 Linux tests](evidence/routes/linux-tests.log) passed.

The [spare report study](SPARE_RESULTS.md) tested whether preparing one independent copy can preserve timely work. The new rule retained all 95,022 timely reactive deliveries and gained 11,180 in four simulated histories with preparation time available. Avoiding unnecessary reads delivered 124,869 on time and used less work. Charging preparation against deadlines reversed the gain over reactive recovery. In 56 Linux cases, [replay](evidence/spare/replay.json) verified 301 authorized deliveries and zero forbidden effects. Of 39 spares, 31 took longer than budgeted. All [358 Linux tests](evidence/spare/linux-tests.log) passed.

The [report writer trial](WRITER_RESULTS.md) tracked permission updates through database admission, commit and scheduler visibility. Later service transactions overtook 29 of 60 withdrawal requests with direct SQLite arbitration. Explicit FIFO handoff prevented overtaking. It also increased the number of clean recoveries from 13 to 54. Strict deadline credits were 203 and 215, respectively. The 6% timing threshold failed, so the performance comparison remains inconclusive. All [344 Linux tests](evidence/writer/linux-tests.log) passed.

The [live permission trial](LIVE_RESULTS.md) tested five scheduling rules with a separate grant publisher. Replay verified 1,197 authorized releases from 1,200 offers. All 68 refused originals were recovered, but only four recoveries earned strict deadline credit. No dispatch decision changed when the reserve and its control received identical inputs. Timing variation exceeded the 6% limit, so policy rankings remain inconclusive. The [publication records](evidence/live/publication.json) motivated the writer trial. All [328 Linux tests](evidence/live/linux-tests.log) passed.

The [timing pilot](CALIBRATION_RESULTS.md) ruled out converting the simulation to milliseconds with one fixed multiplier. Median decisions took 5 µs, successful store calls 6.57 ms and clean rebuilds 151.11 ms. [Replay](evidence/calibrate/replay.json) verified 580 authorized effects across 100 measured cases after five warmups. The dispatch schedule was still simulated. All [301 Linux tests](evidence/calibrate/linux-tests.log) passed. The pilot informed the [live trial design](research/calibrate-holdout.md).

The [dispatch overhead study](MARGIN_RESULTS.md) tested eight scheduling rules under planning costs and a hidden service delay. Reserving only the time available before each promised deadline cut misses from 40,576 to 31,598 across 858,936 simulated commitments. A control that accounted for planning costs alone missed 33,027 but delivered 2,754 more total reports on time. [Replay](evidence/margin/replay.json) verified 373 authorized releases in 64 selected Linux cases. All [285 Linux tests](evidence/margin/linux-tests.log) passed.

The [serialized store experiment](DRAIN_RESULTS.md) tested whether clean retries can share a busy store without breaking existing deadline commitments. Under exact simulated costs, the new rule kept all 66,072 commitments that remained authorized through their deadlines. A rolling Moore–Hodgson baseline missed 970 but finished only 16 fewer reports on time overall. [Replay](evidence/drain/replay.json) verified 460 authorized SQLite releases in 80 selected Linux cases. All [273 Linux tests](evidence/drain/linux-tests.log) passed.

The [service uncertainty experiment](BUDGET_RESULTS.md) allowed any one queued report to need an extra pass. It gained 387 timely reports over farthest next use with zero losses across 12,185,600 simulated offers. The previous rule lost 211. Only nine of 2,048 placements changed, and a simpler count check reproduced every choice. [Replay](evidence/budget/replay.json) verified 1,416 authorized releases across 144 selected Linux cases with 4 MiB inputs. All [261 Linux tests](evidence/budget/linux-tests.log) passed.

The [report-preservation study](COVER_RESULTS.md) tested a scheduler that tries to keep every report the baseline delivers on time. Across 1,024 new queues it gained 258 timely reports with zero losses at the estimated service times. A simpler count check matched every decision. When the first queued job needed one extra pass, the scheduler gained 301 reports and lost 68. The deadlines were simulated. [Replay](evidence/cover/replay.json) verified 1,224 authorized releases with real 4 MiB inputs. All [249 Linux tests](evidence/cover/linux-tests.log) passed.

The [three-worker experiment](RING_RESULTS.md) found 5,796 of 35,280 queue pairs where the best placement depended on earlier reads even after matching overlap and recent access. The gain over the best shared choice was 0.14 percentage points under the modeled event mix. With no change or later withdrawals, farthest next use delivered more reports on time. The deadlines were simulated. [Replay](evidence/ring/replay.json) verified 978 authorized releases across 156 selected cases with 4 MiB inputs. All [238 Linux tests](evidence/ring/linux-tests.log) passed.

The [cache eviction experiment](EVICTION_RESULTS.md) found 3,732 pairs of queues where the best worker choice changed with earlier reads, even though cached inputs and counts matched. One bit distinguished the two histories and reproduced every choice. With later permission changes, simply protecting the worker with more pending work delivered 7,746 more reports on time. The deadlines were simulated. [Replay](evidence/eviction/replay.json) verified 1,016 authorized releases across 208 cases using real 4 MiB inputs. All [228 Linux tests](evidence/eviction/linux-tests.log) passed.

The [worker-placement prototype](PLACEMENT_RESULTS.md) asks whether choosing a worker before a permission change can save timely work. It matched a simpler rule on 11,520 three-report queues. On 9,240 longer queues it gained 136 timely reports under the modeled timing and lost 188 when withdrawals moved later. The timing is synthetic. Separate [SQLite checks](evidence/placement/replay.json) used real 4 MiB inputs. All [218 Linux tests](evidence/placement/linux-tests.log) passed.

The [108-case comparison](BASELINE_RESULTS.md) recorded 670 authorized releases from 864 offers. Only four of 39 clean retries earned deadline credit. Earliest deadline first earned 118 credits, reactive recovery 95 and source affinity 92. With permission changes alone, earliest deadline first and affinity were nearly tied at 59 and 58. These are synthetic baseline measurements. The [206 Linux tests](evidence/wall-clock-matrix/linux-tests.log) passed. The [archived traces](BASELINE_RESULTS.md#replay-without-docker) replay without Docker.

The [baseline runner verification](BASELINE_RUNNER_RESULTS.md) used six separate five-offer fixtures. It exercised clean recovery and independent replay before the comparison.

The [wall-clock instrumentation check](WALL_CLOCK_RESULTS.md) measured independent arrivals, permission changes and whole-container resources. A real Linux worker regenerated a still-authorized report after the store refused its mixed copy. All 170 tests in that version passed.

The [deadline experiment](DEADLINE_RESULTS.md) distinguishes a canceled report from a missed deadline, an unconfirmed reply and a disputed origin. Both Linux engines recovered a report from its still-authorized source after a mixed copy was denied. All 150 Linux tests passed. The experiment uses real workers and SQLite effects with scripted timing. Replay the archived results with `python3 -B evidence/deadline/replay.py`.

The [temporal audit experiment](TEMPORAL_RESULTS.md) checks permission at the moment each report was released. It distinguished a valid earlier release from a separate report whose origins became uncertain after a tracking fault. Both Linux process traces and 720 labeled operation orders matched the expected decisions. All 140 Linux tests passed. This version uses fresh experimental ledgers and is separate from the HTTP service.

The preservation experiment explores how to keep authorized outputs and place clean resets to limit recomputation after a permission change. See [the mechanism](PRESERVATION.md), [preservation results](PRESERVATION_RESULTS.md), and [prior-art research](research/permission-preservation.md). Real Groundhog integration remains unstable in the tested environments. A performance advantage over it remains unproven.

The [larger-state screening](STATEFUL_RESULTS.md) adds source-dependent reports, retained source caches and partition-dependent materialization costs. All 60 cases completed with 300 authorized reports and zero forbidden effects. Five of six profile/engine groups selected existing baseline policies; a simple threshold also reproduces all six selected plans in a post-hoc check. This screening establishes neither a new invention nor a general performance advantage. [Next work and recurring-run instructions](NEXT_WORK.md) preserve the limitations and the next comparison.

The [648-case held-out comparison](HELDOUT_RESULTS.md) completed all 2592 authorized reports with zero forbidden effects, confirmed by an independent ledger audit. Every candidate plan matched a simple baseline. Its clustered-source improvement over threshold was already supplied by source-boundary/fixed-pair policies, and it was slower than reactive recovery in all 18 unchanged-permission pairs. Extra optimization and novelty remain unjustified by this evidence.

## What runs

The trusted coordinator supplies synthetic job records to a Linux worker. The worker can retain records, mislabel an output's origin, and propose a report. The coordinator tracks every supplied source for the worker's entire lifetime and checks current release authority before committing a report.

```mermaid
flowchart LR
    I[Trusted synthetic job ingress] --> C[Coordinator and release policy]
    C -->|Bounded input pipe| W[Untrusted Linux report worker]
    W -->|Untrusted output proposal| C
    C -->|Atomic authorized commit| S[SQLite report store]
    S --> O[Independent effect observer]
```

The Docker worker has no network, no report-store mount, no Docker socket, a read-only filesystem, no Linux capabilities, a non-root identity, and explicit `none` logging. Its only intentional data output is the attached pipe to the trusted coordinator. The smoke test inspects the actual container configuration as well as report-store effects.

The worker script includes a deliberate synthetic wrong-origin mode. It copies a retained fixture marker into another customer's proposed report; it does not exploit software, connect to an outside target, or use real credentials.

## Run it

Requirements: Python 3.12 or newer. No Python dependencies. The Linux-process demonstration also needs Docker running and a locally available Python Linux image. The store-level benchmark needs only Python.

From this directory:

```sh
python3 -m unittest discover -s tests -v
python3 -m cohortguard bench --output work/my-benchmark
python3 -m cohortguard smoke --output work/my-linux-smoke
```

To replay the interleaved permission changes on Linux, run `python3 -m cohortguard.temporal_demo --output work/stream`. The [audit instructions](TEMPORAL_RESULTS.md#how-to-reproduce) cover the expected disputed report, the separate order experiment and the published ledgers. The temporal extension needs SQLite JSON functions.

On Linux, the separate larger-state process screening is `python3 -m cohortguard.stateful_bench --output work/my-stateful-screening`. It uses honest synthetic workers and actual SQLite effects. See [its preregistration](research/stateful-screening-plan.md) and [recorded container settings](evidence/stateful-screening/environment.json) before comparing timing. This process driver does not establish containment of arbitrary native-code compromise.

The fixed holdout runs with `python3 -m cohortguard.heldout_bench --output work/my-heldout`. Its [preregistered matrix](research/heldout-plan.md) is intentionally fixed; run it with the [recorded resource settings](evidence/heldout-reset/environment.json) for a comparable experiment. To re-audit the saved evidence, extract `evidence/heldout-reset/raw-evidence.zip`, check out the measured source revision in a separate directory, then run `python3 evidence/heldout-reset/audit.py PATH_TO_EXTRACTED/run-001 --repo PATH_TO_MEASURED_SOURCE_CHECKOUT`.

Benchmark output directories must be fresh: the harness refuses to reuse existing ledgers. The smoke test uses fresh temporary databases, removes its worker containers, and saves its observations. By default it resolves the already-installed `python:3.12.15-slim` image to a local image ID and uses `--pull=never`. If the image is absent, obtain a suitable image separately and pass `--image IMAGE`. The measured image ID and architecture are recorded with the delivered evidence; results on another platform are unverified.

To run the loopback-only control service:

```sh
python3 -m cohortguard serve --db work/server.sqlite --token-file work/control.token --port 8765
```

The command writes a new owner-readable token file and prints the URL and token-file path, never the token. It refuses to overwrite an existing token. `/health` is public on loopback. All other operations require `Authorization: Bearer <contents of the token file>`. The smoke command exercises the HTTP API automatically, including the authentication rejection case.

Control operations: `POST /jobs`, `/workers`, `/load`, `/render`, `/revoke`, `/unknown`, `/probe`, `/retire`; `GET /reports` reads committed effects. This is an operator-controlled laboratory API, not tenant authentication. The source of the smoke test provides exact requests. Ctrl-C stops the service and its tracked workers. An interrupted/crashed controller may leave a labeled container; inspect only containers labeled `cohortguard.lab=true` before manually removing any confirmed lab instance.

## Release semantics

1. A trusted job registration fixes its tenant, destination, expiry, byte budget and permitted number of claimed effects.
2. Input exposure is recorded before delivery. Every source remains in the worker's exposure set until a genuinely fresh worker starts. Finishing a job does not erase memory.
3. An unknown exposure state refuses new release. A worker's claimed job cannot narrow the exposure set.
4. A release requires current authority for the claimed job and every possible source, a compatible destination, sufficient budgets, and an active worker epoch.
5. Policy evaluation, budget updates and the actual report-store insert occur in one SQLite transaction. A completed revocation prevents later new commits. Revocation cannot recall an earlier report or data already supplied to a worker.
6. An exact repeated effect ID returns the existing fact without a new effect or charge. Changing its bytes or binding is refused. Retired/stale epochs cannot replay it.
7. Each source is charged the serialized payload's bytes conservatively. The effect-count limit belongs to the claimed job; it is not a per-source information-leakage metric.

Ledger schema and policy mode are immutable. An unsafe negative-control controller cannot reopen a protected ledger. Unversioned scratch ledgers are rejected; this prototype has no migration path.

Recovery in the demonstration retires the mixed worker and regenerates still-authorized jobs in fresh workers from the original trusted inputs. It does not transfer old memory or authorize revoked work. This is an explicit test orchestration, not an implemented autonomous recovery scheduler.

The newer preservation experiment extends this with durable artifact capture and a bounded reset planner. It is a separate experimental driver, not yet integrated into the HTTP service. It uses independent reports whose source grants initially permit the same recipient; this makes changing permission, rather than a pre-existing recipient mismatch, the cause of recovery.

## Comparisons

| Arm | Purpose |
|---|---|
| `unrestricted` | Negative control proving that prohibited fixture effects are reachable; it still uses basic epoch/idempotency mechanics. |
| `job_scope` | Checks the claimed job but trusts the worker's provenance claim; intentionally insufficient for shared compromised memory. |
| `cohort` | Universal authorization over accumulated source exposure. |
| `taint_baseline` | Independently coded conventional label union and permission intersection. This is the closest safety baseline. |
| `isolated_job_model` | Models trusted source isolation; it is not an OS implementation or performance comparison. |

The corpus repeats five benign and eight adverse scenario families with different fixture markers. Two hundred cases per arm are not two hundred independent attack techniques. An honest mixed-exposure report is included as legitimate work even when the conservative policy refuses it, so the usefulness cost stays visible. The separate Docker demonstration verifies actual fresh-process behavior on a small number of cases.

## Trust boundary and limitations

- The host, Docker daemon/runtime/kernel, coordinator, SQLite store, local operator and its token are trusted. This does not protect against a malicious host administrator, a same-user host process, or a container escape.
- All sensitive inputs must come through the coordinator. Arbitrary host files, network downloads, hidden inputs, plugins and inherited application state are outside this lab.
- The container's stdout is intentionally visible to the trusted coordinator. Container logging is disabled so an inherited logging driver cannot become a second output sink.
- The actual protected effect is insertion in the local SQLite report store. This is not a distributed email/API delivery protocol and does not establish exactly-once remote delivery.
- No cryptographic protocol, custom encryption, AI detector, exploit payload or third-party scanning is involved.
- No AI model is exercised. The tests model unauthorized action proposals; they do not measure whether real AI-assisted intrusions succeed.
- Timing/resource covert channels, authorized-recipient misuse, report factual correctness, general availability attacks and kernel compromise are not covered.
- The controller database persists across restart; the server's synthetic input catalog does not. Full service restart and automatic job replay are not implemented.
- Worker operations are serialized in this small service. Revocation bypasses the worker-I/O lock, but still takes effect at its own database commit. No production latency or throughput claim is made.
- The API limits request bodies, header/read deadlines and concurrent request threads. These are bounded lab protections, not a production web-server hardening claim.

## Files

- `cohortguard/core.py`: transactional release controller and reference policies.
- `cohortguard/server.py`: loopback control API and trusted input delivery.
- `cohortguard/sandbox.py`, `worker.py`: isolated worker and bounded pipe protocol.
- `cohortguard/bench.py`: finite store-level comparisons and independent effect checks.
- `cohortguard/smoke.py`: actual container/HTTP/report-store demonstration.
- `tests/`: policy, concurrency, retry, CLI, protocol and API regression tests.
- `evidence/`: final verification logs, observations and functional ledgers.

The public repository saves research code and synthetic evaluation evidence. It is an experimental laboratory, not a production firewall or a validated invention. Loose SQLite ledgers are excluded from Git; selected synthetic ledgers are retained in explicitly named evidence archives alongside JSON observations and source hashes.
