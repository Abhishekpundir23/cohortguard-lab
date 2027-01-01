# Recording a report’s complete input set

Frozen on parent `1cec6248bd3933819e7bd270f58fb8493a96fb64` before scoring. This development trial isolates one write-path change. The [prior measurements](../evidence/priced/transactions.json) attributed 117 of 174 large stage deviations to source observation. That association does not establish cause.

## Prior work and scope

[Iskander et al.](https://people.cs.pitt.edu/~adamlee/pubs/2011/iskander2011spcc.pdf#page=4) distinguish a consistent view of authorization from global freshness. [Muniswamy-Reddy, Macko and Seltzer](https://www.seltzer.com/assets/publications/Making-a-Cloud-Provenance-Aware.pdf#page=4) discuss atomic storage of data and provenance. Here the transaction covers the grant checks and recorded origins only. [SQLite](https://www.sqlite.org/isolation.html) serializes writers and [BEGIN IMMEDIATE](https://www.sqlite.org/lang_transaction.html) acquires the write transaction up front. [Group commit](https://www.postgresql.org/docs/current/wal-configuration.html) may share flushes across multiple transactions. This experiment combines three operations in a single transaction. Batching alone provides no basis for a novelty claim.

Can this reduce source recording time and preserve deadline identities without losing provenance or changing release authority in equivalent histories?

## Arms and boundaries

Both arms have the same fixed synthetic report definition, fresh SQLite ledger, immutable input pool, three grant identities (customer, DATA, actual route), worker epochs, FIFO lane and release policy. The serial arm performs three existing observe_read calls. The atomic arm checks every required grant at one common clock sample while holding the writer, then records all three observations and cumulative exposures in that transaction. Keep one ordered read event per source. Do not change SQLite durability or host settings. Input computation starts only after all observations succeed. An observation records possible exposure, never proof of delivery. Immutable escrow and atomic release checks remain independent.

[30 untimed cases](../evidence/readset/boundaries.jsonl) vary customer, shared data and source withdrawal before observation, after the first or second read, after successful observation, and after capture. Use one report A on VX. For the two interior positions, the serial arm revokes between transactions. In the atomic arm, while the first or second read is uncommitted, probe visibility and try to start a write from a second connection with zero wait. Expect no visible prefix and a busy writer. Apply the withdrawal as soon as the observation returns. A second writer cannot commit a change inside a successful atomic declaration. Keep these different histories out of performance comparisons. Record every decision, observed origin and escrow or effect result. No release may survive any of these withdrawals. Add unit checks of missing or expired grants, stale workers, malformed recipes, rollback after a partial write and existing exposure retention.

## Measurement

Use the [256 frozen cases](../evidence/readset/cases.jsonl) and [input generator](../scripts/readset_inputs.py). Four development queues 0, 2, 55 and 61 use the same deadlines and 4–8 MiB customer snapshots as the [route study](route-plan.md). The 128 reserved queues remain untouched. One offline Linux container, 1 CPU, 256 MiB and 64 tasks. Keep one certified queue pool at a time. Record ingestion, initial grants, ledger sizes, transactions, CPU and resource peaks separately.

All originals use the summary route, with no spare. Apply all changes serially after capture and before dispatch. Serve in fixed deadline then index order including denials. Immediately retry an authorized collateral refusal in a new epoch using the opposite source. Never omit late work. Each completed read stage gets one caller timestamp spanning all three origins, regardless of transaction count. Measure from before preparation through final store response. Count a delivery on time only if a successful reply occurs by that report’s relative deadline. Match by queue, block and customer. No future permission changes or measured costs inform preparation or dispatch.

Each queue has six paired repetitions of unchanged grants and each of VX, VY, and VX plus VY withdrawals. Rotate history order and balance which arm runs first within each history. Stress runs twice each with VX plus A, VX plus DX, DATA alone and VX plus DATA. No replacements. Separate stress outcomes from timing claims.

## Evaluation

Reconstruct the full source, epoch, authority and effect history including timestamps, refusals, every payload and the transaction boundaries. Require both paired ledgers to have identical logical mutations after removing timestamps, identical effects and identical attempt sequences. Verify the expected two fewer read transactions per capture, with three read events in both arms. Reject missing, duplicate, forbidden or lost legitimate effects, any inconsistent boundary result, resource violation or incomplete evidence.

For each arm separately, group request durations by queue and exact history. Compute absolute fractional deviations from the six-repeat median. Pool those deviations separately over unchanged and changed primary cases. The nearest-rank p90 must be at most 6% in each of the four cells. Report paired median (serial − atomic) / serial for total observation time and request wall time in each primary group. Keep all outliers. Break down deviations by transaction stage.

To recommend a performance change require all correctness and repeatability checks, at least 15% lower paired median read time and 5% lower wall time in both primary groups, a positive aggregate primary timely gain and no lost timely primary IDs. Otherwise keep the path opt-in and retain the negative result. Even a pass concerns only this serial fixture. No claim about production isolation, concurrent delivery or Groundhog.
