# Two exact routes to one customer report

Frozen 30 December 2026 on parent `1392f36af40652981c38124533ae0dc978ba2b3e` before workload scoring. Development only. No reserved queues or Groundhog reruns.

## Question and precedents

Can choosing the initial data source protect timely reports across source withdrawals without displacing a timely delivery from the cheaper reactive plan? The [spare trial](../SPARE_RESULTS.md) found it cheaper to avoid incidental inputs. Here every source actually contributes to the answer.

[Cohen, Nutt and Serebrenik](https://arxiv.org/abs/cs/0011024) already give equivalent COUNT and SUM rewrites using views. [Amsterdamer, Deutch and Tannen](https://arxiv.org/abs/1101.1110) explain the role of individual values in aggregate provenance. [Nait-Bahloul et al.](https://dl.ifip.org/db/conf/sec/sec2012/BahloulCH12.pdf) derive permissions for materialized views from base policies. [Abiteboul, Bourhis and Vianu, §6](https://drops.dagstuhl.de/storage/00lipics/lipics-vol048-icdt2016/LIPIcs.ICDT.2016.10/LIPIcs.ICDT.2016.10.pdf#page=13) distinguish a visible fact from a derivation with appropriate permissions. Neither alternative queries nor authorized derivations constitute a novelty claim here.

## Contract and preflight

Six customer reports A–F require both count and total cents. Each scenario has its own immutable snapshot s1. D reads detailed sales, one integer amount per byte. V reads exact 64 KiB partition counts and sums. At trusted ingestion check every row and partition against the synthetic specification, interval coverage, identities and snapshot. Before scoring verify both answers independently against a closed form. Test stale, overlapping, missing, incorrect and compensating partitions. Keep preflight separate from customer service and measure it. No precalculated answer is passed to the worker.

All arms have identical grants for customer, underlying DATA, and group-specific sources VX, VY, DX, DY. Each capture must bind all three actual reads, including the customer and DATA. Revoking a source leaves the other route available only while the other two grants survive. Losing the customer grant, DATA or both group routes prevents every release for that customer. Equal bytes never authorize a substitute. The trusted service mediates reads, privately captures in separate logical epochs, validates origins and submits to the existing transactional release controller. The planner gets no authority.

## Choices and histories

Use [route_inputs.py](../scripts/route_inputs.py) to map just the first 128 development queues. Assign missing groups X then Y. Convert pass count p to 2 + 2p MiB. Each due time is 180 + 8 × label ms from request arrival. All plans prepare one route per report with at most one opposite-route spare overall. Choose from jobs alone. Publish all changes serially through the same FIFO lane after preparation and before attempts. Attempt the original unless it lost its source and an available spare retains its own. After refusal, immediately rebuild once in a new epoch if all necessary grants for the opposite route are live. Every late report finishes. The maximum is 12 captures including originals, optional spare and repairs.

Equally weighted primary histories are unchanged, loss of VX, VY, DX or DY. Stress pairs VX with VY, DX, A or DATA, plus a DATA-only withdrawal. Keep these out of planning. Use integer nanoseconds and start with these rounded hypotheses in milliseconds, without fitting to this run.

| Operation | Modeled ms |
|---|---:|
| V including capture | 30 |
| D including capture | 30 + 4 per MiB |
| Publish one withdrawal | 5 |
| Inspect and store | 8 |
| Inspect and refuse | 1 |

Charge every prepared copy and repair. Forecast no planner overhead, then measure its impact on real deadlines. The model approximates a sequence of six SQLite mutations per build plus detail scan time. The purpose is to test sensitivity to planning and price error. Do not interpret logical prices as measured latency.

Schedule eligible jobs by earliest deadline then index. The cheap arm keeps that order. For the others use Moore–Hodgson with predicted duration including any refusal and repair. Starting at service time, add each job in deadline order, removing the longest retained job if the prefix misses the current deadline (largest index on ties). Process survivors then removed jobs then terminal refusals, each group in deadline order. Recompute once after publication from actual elapsed time in Linux. No future events or service preemption.

| Arm | Preparation |
|---|---|
| cheap | All V, earliest deadline dispatch |
| reactive | All V, Moore–Hodgson |
| split | DVDVDV |
| spare | All V plus D for the earliest deadline, lowest index on ties |
| count | Maximize timely reports over all five primary histories |
| preserve | Same objective, requiring every timely reactive ID to survive in its own history |

Both searches consider all 64 routes times seven spare choices. Break ties by smaller preparation cost, lexicographically smaller route string and smaller spare index, with −1 for no spare. Report decision differences, ID gains and losses against reactive and absolute timely counts. Independently recompute the choices and service schedule. The primary no-loss property is by construction in the model. Test separately whether it survives stress and measured timing.

## Linux diagnostic and failure criteria

Run [168 frozen cases](../evidence/routes/cases.jsonl) in one offline Linux container on one CPU with 256 MiB and 64 tasks. Two development queues, six arms, five unchanged repeats and one of each changed history per arm and queue. Rotate arms. No replacements. Reuse only the two trusted, separately certified immutable input pools. Use a fresh SQLite ledger per case. Record grant setup and ingestion outside the request deadline, and time every planner call, read, capture, publication, validation and store response inside it. Count a timely report only on an actual successful response at or before its deadline. Report setup and CPU costs and peak memory separately.

For each queue and arm take the median time from arrival to last response on the five unchanged runs. Pool the 60 absolute fractional deviations from those medians and take nearest-rank p90. Above 6% makes timing comparisons inconclusive. Even below it, changed histories have no repeats and are diagnostic only. Fail correctness on missing cases, budget errors, model disagreement, unsound input certification, incorrect provenance, wrong bytes, missing legitimate effects, forbidden effects or duplicates. Replay all histories independently, including caller refusals absent from SQLite. Keep failures. Advance only if the candidate improves over the strongest baseline without losing timely reactive IDs under both primary and stress conditions and passes repeatability. An honest local workload cannot establish containment, production readiness or protection against AI attacks.
