# Can the runner tell recovery from timely delivery?

27 December 2026. **Four reports were regenerated after a collateral revocation. Two met their deadlines and two finished late.** The distinction matters for the next comparison. A count of successful releases alone would have credited all four equally.

The [implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/267a4cc9ff06305438d70868f6e412c77a24f3e1) passed [198 Linux tests](evidence/baseline-runner/linux-tests.log). All six separate verification cases completed in fresh containers. An independent replay of the [archived observations and ledgers](evidence/baseline-runner/checks.zip) reproduced the saved summary byte for byte. The [108-case comparison](BASELINE_RESULTS.md) followed this verification.

## What ran

Each verification case offered five reports from sources A, B, A, C and B. The first three arrived at time zero, the others at 20 and 25 ms. Each received one pass over 4 MiB of synthetic input. A's withdrawal was scheduled for 250 ms. The [fixture manifest](evidence/baseline-runner/manifest.json) differs from the [frozen comparison](research/wall-clock-plan.md) in task count, arrivals, work, deadlines and policy timing.

| Observation across the six fixtures | Count |
|---|---:|
| Offers / admissions | 30 / 30 |
| Authorized local effects / release charges | 24 / 24 |
| Original acknowledgments by deadline | 18 |
| Also acknowledged before every scheduled origin withdrawal | 17 |
| Late acknowledgments | 6 |
| Canceled because the required generation was withdrawn | 6 |
| Refused mixed copies / clean regenerations | 4 / 4 |

The store logged 124 authority events including 28 reads, 28 captures and 24 commits. All six integrity checks passed. The [summary](evidence/baseline-runner/summary.json) retains every case. These repeated checks provide examples of the following paths.

- Reactive FIFO selected A then B on each engine. A was still in the worker's exposure set when it computed B. Both mixed copies were refused. Clean B acknowledgments arrived at 575.026 and 485.759 ms against a 900 ms deadline.
- Earliest deadline first selected the third offer first, followed by C. Both clean C releases succeeded after the initial mixed refusal. Their acknowledgments at 577.369 and 473.858 ms missed C's 350 ms deadline.
- Source affinity used two separate workers. It evicted A, loaded C in that slot and reused B in the other. In the fork check, the A release call ran from 244.390 to 254.540 ms. Revocation was invoked at 255.081 ms. The release was historically authorized at event 7, before event 8. Its acknowledgment crossed the scheduled 250 ms boundary, so it earned no conservative credit.

The order of the two times in each pair is fresh process then warm fork. C was late in all six fixtures. These are single verification traces per combination. They cannot rank the policies or establish a speedup.

## How the runner handles a concurrent denial

The [policy](cohortguard/baseline_policy.py) sees arrived recipes, observed changes, completed task IDs and two immutable slot summaries. Only one worker scans at a time. The independent publishers continue during scans. A scheduling choice never supplies authority to read or release.

The [coordinator](cohortguard/baseline_runner.py) records the last event sequence and revoked generations inside the existing SQLite write transaction. [SQLite serializes writers](https://sqlite.org/isolation.html), so this observation distinguishes a collateral-only refusal from a required withdrawal even when the publisher has not yet delivered the change. A collateral-only refusal allows one immediate clean regeneration in the same slot. A required withdrawal ends that task. If the required grant disappears during the reset, the new read can still be denied. The [injected-clock tests](tests/test_baseline_injected.py) check all three paths with real SQLite transactions, tiny synthetic inputs and simulated scan costs.

The [replay](cohortguard/baseline_audit.py) reconstructs eligible choices independently, checks observed change order against transaction intervals, consumes every worker mutation, recalculates expected report bytes and reconciles release counts with the temporal audit. It rejects omitted work, incorrect slot assignments, stale visibility, altered denial observations, overlapping operations and inconsistent effects. The scheduler remains cooperative. The broker, clock and local evidence store are trusted.

## Resources and failure accounting

Each case used one CPU quota, 256 MiB memory and a 64-task limit for the whole container. Group memory peaks ranged from 42.98 to 58.77 MiB. CPU use since group creation through the end sample ranged from 850,847 to 937,736 µs. The counters cover worker creation, publisher threads, computation, resets, the broker, escrow and shutdown. The service clock starts after separate controller and grant setup. Saving each completed dispatch synchronously costs time and can delay the next dispatch. Post-run verification and final output serialization are excluded from the service interval.

The host [watchdog](scripts/baseline_container.py) bounds creation and startup separately, then allows 60 seconds from the host-observed successful start. It [waits for the exit code](https://docs.docker.com/reference/cli/docker/container/wait/), checks the OOM flag and [removes the owned container](https://docs.docker.com/reference/cli/docker/container/rm/). All six cleanups succeeded. Timeout behavior was checked with a simulated Docker client. No live timeout or out-of-memory condition occurred.

A hard stop can leave an incomplete current dispatch and missing timing or resource samples. The prewritten manifest preserves all offers. The synced journal preserves finished decisions. A failed case earns zero credit. The [batch coordinator](scripts/baseline_batch.py) retains failures and stops on audit inconsistency. It never retries a case. No result here establishes containment, invention or an advantage over Groundhog. Its [integration limitations](PRESERVATION_RESULTS.md#groundhog-reproduction) remain in force.

## Reproduce

Use the [source revision](https://github.com/Abhishekpundir23/cohortguard-lab/commit/267a4cc9ff06305438d70868f6e412c77a24f3e1) and Python 3.12 with SQLite JSON functions. The [environment record](evidence/baseline-runner/environment.json) gives image, commands and hashes. To replay the published checks from the checkout containing the archive, use a fresh destination.

```sh
python3 -B -m zipfile -e evidence/baseline-runner/checks.zip work/check-replay
python3 -B -m scripts.baseline_batch --verify work/check-replay/checks-001
```

To run the tests and fresh verification fixtures with the pinned local Linux image and Docker available, use the commands below. Native macOS skips Linux-only tests. The published full suite used the container template in the environment record.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B -m scripts.baseline_batch --checks work/new-checks
python3 -B -m scripts.baseline_batch --verify work/new-checks
```

The subsequent experiment used the archived 108-case matrix with the original deadlines and rotation. It excluded these verification fixtures.
