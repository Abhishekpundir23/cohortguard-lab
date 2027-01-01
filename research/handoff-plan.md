# What happens between recording a read and handing out its input?

Frozen on parent `262390799fd1bdb796a4de37a8d3b2cc33b7c69f`. The [last experiment](../READSET_RESULTS.md) saw three extra private captures when the writer delayed a withdrawal. Test whether a trusted broker can stop a matching handoff while retaining the completed observation if the withdrawal falls through. An observation records possible exposure. It is never itself a right to read again.

[Park and Sandhu](https://profsandhu.com/journals/tissec/p128-park.pdf#page=19) describe event-driven authorization during use. [Chubby section 2.7](https://atc.usenix.org/legacy/events/osdi06/tech/full_papers/burrows/burrows_html/index.html) invalidates cached data before modification and discusses blocking accesses during invalidation. These are precedents for cancellation and waiting. An unpublished request to withdraw a grant and a committed withdrawal have different meanings here. Novelty requires separate evidence.

## Decisions

Every arm starts a clean logical worker epoch, records customer, DATA and the exact route together, then takes a fresh SQLite writer transaction to check the epoch, observed origins and current grant state. The first selected input reference moves under a short lock shared with notice admission. Pending IDs are bound to grants. They can only stop or delay the handoff. Nothing in the notice channel can authorize a read or an effect. Release always uses the existing immutable escrow and current-authority commit. Nonexpiring grants, no regrant, trusted in-process callers.

- Recheck uses the current grant decision even when a change is pending.
- Cancel additionally discards the epoch when an unresolved notice covers a required source. On abort a fresh epoch can retry the same route.
- Park instead retains the unused observation on a match and rechecks all three grants before resuming in that epoch. A withdrawn route still requires a clean epoch to use another source. No previously observed origin can be removed.
- Compare Park's decisions with a simple rule that waits on any matching outstanding notice then rechecks. This last control is a logical comparison only. Report equivalence as a negative result.

## Schedule

Use [216 fixed cases](../evidence/handoff/cases.jsonl) from [development queue 0](../scripts/handoff_inputs.py), six repeats of 12 histories with all six arm orders per history. Keep the 128 reserved queues unused. Retain the same 36 MiB of detail input and certified partition totals. One synchronous report lane and one publisher thread with separate SQLite transactions. Offline Linux, one CPU quota, 256 MiB and 64 tasks. A 30 second limit on each cross-thread barrier. Use default SQLite durability and a fresh bind-mounted ledger per case. Do not replace failures.

A goes first on VX. Then serve B through F by deadline and index, initially using V. Each can retry once on a legal route after failure. Use actual detail bytes for D and only certified partitions for V. No spare, precomputed answer or future change in a service decision. All notices and durable settlements use the same barrier positions in every arm. The publisher issues the notice while the first observation is being written, between the fresh check and handoff decision, before both check and durable withdrawal, after an already durable withdrawal, or after input transfer, according to the registry. In the delayed case the notice arrives after the failed check. Resolve pending changes after the first handoff decision and before any report computation. A duplicate notice repeats the same ID. An abort leaves grants unchanged. A handoff that already occurred cannot be taken back.

Count work from just before starting A through the last service reply, including barriers. Report setup separately. Compare successful effect replies with each original relative deadline. Measure notice arrival to durable commit completion separately from aborted, repeated and delayed notices. Preserve raw caller and publisher clocks, transactions, final ledgers, cumulative exposures, private payload bytes, input transfers, canceled attempt costs, CPU and cgroup counters. Timing includes scripted waits and is not an estimate of natural contention.

## Criteria

Reject any missing, duplicate or forbidden effect, payload or source mismatch, incomplete trace, grant or epoch error, unaccounted handoff, resource violation or missed barrier. Reconcile the full ledger and the results of an independent recount. Recheck must never transfer an already durably withdrawn input. Cancel and Park must additionally avoid every transfer covered by a pending notice. A successful outcome for Park must avoid at least one canceled epoch restart on abort, cause no extra unrelated cancellations, and lose no authorized reports. Compare first transfers, denied escrow bytes and attempt histories separately from timing.

For each arm pool absolute fractional deviations from the six-repeat median wall time for each history. Require nearest-rank p90 at most 6% in each arm. Require positive total timely gains and zero lost timely customer identities against both measured baselines for any performance recommendation. Keep all outliers. A pass would apply only to this fixture. No process containment, attack prevention, Groundhog speed or general novelty claim.
