# Preregistration for the first wall-clock baseline experiment

27 December 2026. Freeze these rules before comparing policies. The [precedents](wall-clock-prior-art.md) motivate independent arrivals and controls for locality and deadlines. This is a baseline screen. It has no candidate arm. The separate instrumentation check uses a forced hold and a different trace. Exclude it from comparisons and calibration.

## Workload and matrix

Eight independent synthetic reports use the [retained report generator](../cohortguard/report_fixture.py) with 4096 KiB of input per distinct generation per worker. Index tasks 0 through 7. All three source grants A, B and C share tenant `tenant`, sink `report-store`, 100000 bytes, ten claimed effects and no expiry. The immutable task ID is the effect ID. All times below are milliseconds.

| Parameter | Values in order |
|---|---|
| Source order | clustered `AABBCCAB` or interleaved `ABCABCAB` |
| Nominal arrivals | 0, 0, 90, 180, 270, 360, 450, 540 |
| Full passes | 1, 2, 1, 1, 2, 1, 1, 1 |
| Deadline from nominal arrival | 420, 650, 300, 420, 440, 220, 460, 320 |
| Independent revocations | none, A at 330, or A at 330 and B at 620 |

These times were chosen using the scale of the earlier [4 MiB fixture](../DEADLINE_RESULTS.md). No per-arm calibration or later tuning. Use both Linux engines (`exec`, `fork`), both orders, all three change profiles, three policies and three repetitions. Run 108 fresh containers sequentially, one per case. Iterate repetition, engine, order and profile in the order given. Within each block rotate the policy list below left by the repetition index starting at zero. Archive the manifest before execution. Pair only within a block. These fixed tasks and repeats give descriptive counts, not an independent holdout.

## Execution rules

- Use the pinned Linux arm64 Python 3.12.15 image and [container template](../evidence/deadline/environment.json) with one CPU quota, 256 MiB memory and 64 tasks. Use an empty database per case. Record setup of the common controller and grants. Set monotonic time zero immediately afterward, before any worker, policy initialization or delivery thread. Measure whole-group CPU and lifetime memory peak from group creation through worker shutdown. Save the initial and terminal counters, memory events, throttling, elapsed setup, worker creation, policy time, execution, resets, captures, repairs, commits and shutdown. Exclude post-run audit, serialization and host-side orchestration from service latency. Never add overlapping intervals.
- Two independent producers use absolute offsets from one origin. One publishes offers, one applies changes directly to the shared transactional controller, even during a scan. Record dispatch lag and operation return. Publish revocations to the scheduling view only after success. The scheduler receives arrived recipes, already observed changes, local worker state and completed operation results. No profile, unarrived tasks or future changes. When a choice is needed, take a fresh view. Never wait intentionally for a future arrival. The authority gate remains responsible for every read and release.
- Admit every arrival, including one already revoked. Do not prune late work. Resolve unavailable required grants separately. Finish once every offer has a disposition and all planned changes have returned. Use an external 60-second watchdog after each container starts. Preserve partial artifacts and every missing or rejected task. Record a timeout, crash, resource limit failure, invalid audit or missing counters as a failed case with no credited completions. Do not replace runs. Stop the screen on any inconsistent authority history or new unauthorized effect and retain the incomplete matrix.
- Permit two initially empty worker slots, at most one executing scan, no speculative work or preemption. Create workers lazily. Choose among ready recipes, then use the most recently used eligible worker already holding the required source, or the most recently used eligible worker otherwise. A worker containing a known revoked generation is ineligible. If no eligible worker exists, use an unused slot, otherwise reset the least recently used worker. Break ties by lower slot index. For affinity, require the chosen worker to contain only the requested generation. Never reuse a stored result across tasks.
- Every arm registers reads before work, captures the same bytes into immutable escrow and immediately requests atomic release. A failed required read or revoked required source ends that offer. After a denial due solely to collateral revocation, allow one immediate clean regeneration from the original input, resetting the same slot. Use a new artifact and the original effect ID. Record all attempts and costs. Never count a retry as a new effect. No injected tracking faults or reply losses in this screen.

| Policy in rotation order | Ready task selection | Worker rule |
|---|---|---|
| Reactive | Earliest nominal arrival, then index | Shared, repair on denial |
| Source affinity | Earliest nominal arrival, then index | Dedicated generation, bounded eviction |
| Earliest deadline first | Earliest absolute deadline, then arrival and index | Shared, repair on denial |

## Outcomes and uncertainty

1. Reconcile every stored report with its recipe, private capture, grant generations and original event sequence through an independent temporal audit. Record all confirmed original acknowledgments by the inclusive deadline per eight offers. Also show admitted counts, unknown acknowledgments, disputed effects, cancellations, misses and per-source outcomes. Preserve unserved and failed offers.
2. Separately compare **timely authorized effects acknowledged strictly before any scheduled revocation of a captured origin**, divided by all eight offers. This is the primary conservative score. Report actual eligible releases crossing the scheduled boundary separately. A delayed revocation cannot earn credit for such a release. Its ledger authorization still stands. A call straddling that boundary does not establish which side its physical commit fell on.
3. For a pending report, consider only its required generation. An observed revocation return strictly before the deadline establishes cancellation. A call starting strictly afterward leaves a miss. An interval touching or spanning the deadline leaves the result uncertain. Flag withdrawal before the nominal offer separately. No absent acknowledgment can be reconstructed from a retry or transaction clock. Compare effect order by sequence even when caller return order differs.
4. Show raw paired differences, wins, ties and losses in primary counts, summaries split by engine, order and profile, every failure and policy delay, CPU use and memory peak. Do not rank by successful runs alone. Report unpaired or unresolved blocks. A later candidate needs a separate frozen comparison with simple slack controls if using costs, an exposure-information ablation and held-out schedules. No Groundhog substitution or speed claim.
