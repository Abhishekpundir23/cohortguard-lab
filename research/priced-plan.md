# Can a planner afford to change one route?

Development protocol frozen before calibration and scoring. Parent `a95b9c612365b2543b10b0804c75739a68e75b07`. No reserved queues. The [route study](../ROUTE_RESULTS.md) found only two different choices between 448 plans and a seven-plan restriction on 128 queues. It measured the cost of planning on queues where neither search switched inputs.

## Precedents and question

[Ilyas et al.](https://cs.uwaterloo.ca/~ilyas/papers/MOPT.pdf) consider whether extra optimization time will pay off. [Van den Akker, Hoogeveen and Stoef](https://link.springer.com/article/10.1007/s10951-018-0559-z) study recovering a customer schedule under processing-time scenarios. [Drwal and Józefczyk](https://link.springer.com/article/10.1007/s10479-019-03263-6) study regret with interval processing times. The test here compares the actual IDs delivered on time to a reactive reference separately for each possible withdrawal. Can a planner change one source while retaining those IDs for every integer delay in a calibrated planning interval? No general novelty or optimality claim.

## Calibration

Run [40 cases](../evidence/priced/pilot.jsonl) on development queues 3 and 4 in a separate fresh offline container. Prepare all summaries or alternate DVDVDV, using the earlier route prices for pilot dispatch. From verified operation durations derive three componentwise price vectors at nearest ranks 25%, 50%, 75%. Pool summary builds. Split detail builds by 4, 6, 8 MiB. Separate validation plus successful store, validation plus denial, and one grant publication. Include every observation. These are three discrete price scenarios. No guarantee for intermediate or independently varying prices follows.

Probe all five online selection algorithms on the two calibration queues for 15 rotations each. Use these prices and a provisional 1 ms guard interval. Freeze each median selection cost for logical scoring. Freeze the guard budget at 125% of its nearest-rank p90 time, rounded up to integer nanoseconds. Record all samples. Lock prices and execution order before the main run. Never recalibrate from comparison rows.

## Common contract

Use the existing [snapshot and grant contract](route-plan.md), source checks, original deadline labels, one opposite spare slot, FIFO lane, visibility, escrow and fresh retry opportunity. Every job requires its customer, DATA and the actual source. Every effect requires atomic authorization. The broker holds authority independently of all scheduling. All arms finish late and terminal jobs. Use the same Moore–Hodgson dispatch with the frozen median prices and observed elapsed time once publication has finished. The optimizer sees only jobs and prices when preparing. Request timing starts before route selection and includes abstentions, preparation, publication, dispatch, validation, store and recovery. Ingestion and initial grants are measured separately.

The [600 cases](../evidence/priced/cases.jsonl) use queue 0 as the no-switch control and deliberately selected witnesses 2, 55, 57 and 61. Each has three repeats of unchanged, VX, VY, DX and DY loss, then one of each prior stress history. Rotate arms within each block. Use one certified input pool per queue and release it before the next. Run with one CPU, 256 MiB, 64 tasks and no network. No substitution or discarded cases.

## Plans

- Reactive starts with six summaries. Count maximizes the number of timely deliveries across five primary histories under median prices. Preserve adds an ID inclusion requirement against reactive for each history. Both enumerate 448 plans. Seven uses the Preserve rule restricted to all summaries or one detailed original. These rank plans before selection overhead. Break ties by smaller preparation cost, lexicographically smaller route string then lower spare index (−1 for none).
- Guard considers each single substitution. For every price vector and primary history compare against reactive without planning delay. Model dispatch and execution at that vector. Reject any substitution that loses a timely reactive ID for any integer planning delay from zero through the budget inclusive. Score by summing the minimum additional timely count over delays in each of the 15 scenarios. Use the same ties with median preparation cost. Require a positive gain, otherwise abstain. If selection itself exceeds budget before returning a plan, fall back to reactive. No promise for a fallback, for service cost drift or for unmodeled histories.
- Fixed uses the prior witness routes from [the registry generator](../scripts/priced_inputs.py), including Count's queue 57 choice and Preserve's other choices. This deliberately exercises real detail substitutions even if fresh decisions abstain. It is a diagnostic selected from prior data, excluded from the online winner criterion.

Compute the next possible deadline crossing on each admission and completion path. Independently check against all possible subset-duration crossings. With fixed durations, each comparison is a deadline against preparation plus publication plus delay plus a subset sum. Equal times count as timely. After a path changes, recompute the next crossing. Test intermediate delays as well as endpoints.

## Evaluation

Replay all 128 prior development queues at median prices. Charge each online policy its calibration median even when it abstains. For diagnostic fixed use its known witness route only in Linux. Compare real response time against the deadline and match identities per queue, history and repeat. Record counts, gross gains and losses against reactive and any overruns. Reconstruct each preparation, dispatch, read, epoch, actual bytes, authority history, refusal and effect independently. Reject missing evidence, resource violations, wrong decisions, incomplete or forbidden effects.

For each arm, queue and unchanged or single-change history, compute absolute fractional wall deviations from the three-repeat median. Require nearest-rank p90 at most 6% separately over unchanged and single-change observations. Diagnose outliers by operation. Stress has no repeated timing claim. Do not advance Guard unless both limits hold, it beats the best other online total on the combined primary cases and loses no timely reactive IDs on primary or stress. No production, containment or Groundhog comparison claim.
