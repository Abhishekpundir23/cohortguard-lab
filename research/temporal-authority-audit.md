# Design gate before streaming report commits

Design recorded 26 December 2026. The [27 December results](../TEMPORAL_RESULTS.md) cover the ordered ledger, independent replay, and controlled Linux traces. The [deadline fixture](../DEADLINE_RESULTS.md) covers the logical clock and original response accounting. The schema gaps below describe the original version 1 ledger. Wall-clock scheduling comparisons remain future work.

The first implementation should establish a trustworthy temporal audit before adding a deadline optimizer. Removing the batch barrier changes what an authorized result means: a report committed before a later revocation remains an existing effect. Joining every effect to the final `jobs.revoked` value would incorrectly flag it as forbidden.

## Required semantics

**Grant identity and recipe.** Treat the existing immutable `job_id` as a grant-generation identifier. Registration fixes its destination, expiry and budgets; revocation is permanent. A later grant for the same human-readable source needs a different generation identifier and must never revive an old artifact or retained input. Keep a trusted immutable task catalog containing recipe identity, required grant generations, input-version identities, arrival and deadline. The recipe determines whether work remains meaningful and authorized; the artifact's conservative origin set separately controls whether its existing bytes may be released. A worker supplies neither set. The first implementation can keep unique generation IDs and no regrant operation; it need not add a mutable source alias.

**Authority order.** Assign a monitor-owned increasing event sequence in the same SQLite write transaction as each relevant mutation. Successful transaction order is the authoritative order for grant creation, revocation and new local effects. A sequence allocated by a transaction that rolls back must not appear as a committed event. A committed revocation preceding a new effect prevents that effect if any captured source uses that generation. An effect preceding revocation remains committed. Concurrent callers are judged by this serialized order, not request-arrival timestamps or which thread called first. SQLite's write serialization supports this local design; it is not a distributed-effect protocol. [SQLite isolation documentation](https://sqlite.org/isolation.html)

**Capture and release.** Capture copies complete bytes and the monitor's accumulated exposure into private escrow. It is neither a release nor a grant. Revocation after input delivery but before capture can therefore leave a private artifact, while its later new release must fail. A later ordinary read does not retroactively change an earlier immutable capture. Retirement ends further capture rights but does not revoke previously captured bytes. Every new effect still checks the captured sources, destination, expiry, quotas and provenance faults in its own transaction. Advisory eligibility and scheduler estimates confer no authority.

**Retries.** An exact retry of an existing effect returns the original fact, original event sequence and original completion evidence. It creates no new effect, quota charge, on-time completion or current permission. Conflicting bytes, destination, artifact or generation binding fail. A retry after revocation or provenance-fault discovery must not be counted as a new successful release. Record request attempts separately from committed effects.

**Unknown provenance.** A discovered tracking fault for `(worker_id, epoch)` blocks new release of every pending artifact from that epoch, including artifacts captured before discovery and from a retired epoch. The earliest actual start of the fault may be unknown. Keep discovery sequence and scope; do not invent a precise fault-onset time. Earlier committed effects cannot be recalled. Their historical authority order can still be reconstructed, but their origin completeness is now disputed. Report that as a separate audit outcome rather than certifying zero disclosure, silently deleting the effects, or treating the late discovery as an ordinary forward-only revocation. Artifacts from unrelated epochs remain governed by their own provenance.

**Time is separate from order.** `effects.created_at` and `escrow_artifacts.captured_at` currently sample `clock()` inside a transaction. They are not durable-commit timestamps. Sequence numbers resolve permission races; monotonic run-relative time measures latency. Preserve `authorization_checked_at` separately from timestamps observed immediately before a commit attempt and after the transaction successfully returns. For real expiry, the existing check evaluates time inside the transaction; it does not prove that storage commit completed before that expiry. The first temporal audit should use deterministic logical revocation/expiry events and label any real-time expiry claim unsupported until the sampling and commit contract is explicit.

## Deadlines and legitimate work

Use the operational metric **successful durable-commit acknowledgment by the deadline**: the trusted controller observes successful return from the original transaction no later than the task's monotonic deadline. This is conservative relative to the actual storage commit and includes store latency. Do not use a worker's finish timestamp, the earlier authority-check clock sample, or an idempotent retry's return time. If a crash leaves a persisted effect without trustworthy acknowledgment timing, record completion with timing unknown; do not infer an on-time success from `created_at`.

For each task, preserve distinct outcomes:

- Completed while authorized: retain its original acknowledgment time, even if a required grant is revoked afterward. Mark on-time or late against the original deadline.
- Canceled before its deadline and before completion because a required recipe generation became unavailable: count canceled work separately from legitimate deadline misses. A later revocation cannot erase a miss that already occurred at the deadline.
- Still authorized at its deadline but not acknowledged by then: count a legitimate miss, including scheduler rejection, resource exhaustion, execution failure and collateral contamination. Record those causes separately. Revocation of a source absent from the recipe cannot turn such a task into a legitimate cancellation.
- Uncertain provenance or missing timing evidence: retain the task and uncertainty in coverage counts; do not remove it from unfavorable denominators.

Freeze tie handling. In deterministic traces, external policy events at logical time `t` precede dispatch/commit attempts at `t`; an already committed earlier sequence survives. The deadline is inclusive for an acknowledgment at its exact time. Actual concurrent runs use committed event order and record timing uncertainty; wall-clock equality alone cannot recover the order.

Record all offered tasks, admitted tasks and rejections. A scheduler must not improve its reported completion fraction simply by rejecting difficult authorized work. Report offered-work on-time completion, admitted-work completion, cancellation, rejection and per-source or per-tenant misses together. Report queue wait, first execution, reset, repair and commit time separately where measured, without adding overlapping CPU/wall intervals.

## Event traces and fair comparisons

The existing `before_capture` hook runs after computation returns. It tests a permission change at the capture boundary, not interruption during a scan. A task-indexed event means “after this many logical tasks,” which can occur at different elapsed times under different policies. Retain that mode for reproducible correctness tests and label it accordingly.

A future service experiment needs an independent fixed arrival/revocation schedule relative to one run start. Record each event's scheduled time, dispatch time and successful authority-transaction acknowledgment, including delay caused by the database or scheduler. The authoritative change is the completed ledger transaction, not the intended timer deadline. Delayed policy application is itself an observed service limitation; do not silently treat it as timely or use later effective revocation to advertise a security advantage. Do not mix logical-position and wall-clock events in one performance population.

All arms receive the same offered tasks, initial grants, output granularity, future-event visibility, release checks and permitted repair opportunities. A planner may inspect only arrived tasks and already observed changes; it cannot inspect the evaluator's future trace or claim a known full queue is an online arrival model. Freeze calibration, policy parameters, event distributions and stop rules before measurement. A hypothetical clairvoyant bound must be labeled separately.

Use the same whole-container CPU quota, total memory, process count and worker-concurrency limit. Include controller, reset manager, escrow, cached workers and any trusted combiner in resource accounting. Worker high-water RSS is insufficient. Record container-wide memory/CPU observations and failures; a memory cap alone does not establish pressure. Include a simple source-affinity pool as a competing design when multiple retained contexts are permitted. Charge its initial construction, retained memory and eviction/rematerialization costs; likewise charge candidate planning and metadata. Never give one arm extra warm workers or free setup. Keep admission and deadline rules fixed while comparing reset policies.

## Current schema gaps

| Existing behavior | Missing evidence or interface |
|---|---|
| `jobs` stores immutable terms, a final `revoked` bit and mutable counters. | No creation/revocation event sequence, revocation time or authority history. Immutable IDs already prevent same-ID resurrection; no mutable regrant is needed for the first increment. |
| `workers` replaces the current epoch row; historical `exposures` remain. | No ordered epoch lifecycle or ordered input-delivery record. Final exposure rows cannot independently reconstruct exactly which reads preceded capture. |
| `escrow_artifacts` stores bytes, source count and an in-transaction clock sample; `escrow_sources` freezes origins. | No capture event sequence or task-recipe/input-version binding. The trusted task catalog exists only in benchmark orchestration. |
| `escrow_epoch_faults` records the affected epoch. | No discovery sequence, timing or historical-confidence classification for effects committed before discovery. |
| `effects` and `escrow_effects` bind the actual local effect to its artifact. | No original authority-event sequence or original commit-ack observation. Wall-clock `created_at` is not sufficient to order ties or establish a deadline. |
| `commit_artifact` checks current authority and quota within `BEGIN IMMEDIATE`. | The decision is safe for the modeled current state, but a later independent audit cannot reconstruct preceding state from final counters alone. Attempt, denial and retry observations also need separate accounting. |
| `recovery_bench` commits after the batch and audits final revocation flags. | Streaming needs a temporal auditor and an offered-task outcome catalog. Its existing timing list omits failed/canceled task histories and has no deadline definition. |

History must be written by the trusted monitor inside each mutation's transaction. A wrapper that appends to a JSON file after a controller call leaves crash windows and is insufficient as the authoritative history. A separate diagnostic attempt journal can still be useful. Direct database mutation remains outside the trusted API contract; no tamper-resistant log or malicious-host guarantee is proposed.

## Smallest next implementation

1. Add an explicitly versioned history extension for **fresh experimental ledgers**. Preserve older evidence and reject unsupported or partial extensions; do not silently migrate historical databases. Record grant registration, epoch start/retirement, observed reads, immutable capture, revocation, provenance-fault discovery and each new effect, atomically with the corresponding existing mutation. Require every mutation to use the history-aware controller, including immediate releases if allowed; otherwise explicitly disallow that path in the new driver.
2. Return original sequence identifiers for commits and retries. Retain trusted task recipes and deterministic logical event traces. Add an independent replay auditor that reconstructs grants, exposure, artifact bindings, faults and pre-effect quota use in event order without calling the controller's authorization helper. Compare it with the actual effects table, and reject missing, duplicate, mismatched or unsupported history. Distinguish authority violations from later-disputed provenance.
3. Add a small deterministic streaming correctness driver with an injected clock, exact event order and commit-ack observations. Keep scheduling simple and fixed. Only after its temporal audit passes should a separately preregistered wall-clock/deadline/resource experiment compare schedulers. This sequence implements measurement correctness before a second optimization mechanism.

## Required test matrix

Existing authorization and idempotency tests remain; the new assertions concern history, audit reconstruction and deadline classification.

| Controlled scenario | Required observation |
|---|---|
| Commit A, then revoke A | The original effect remains historically authorized; final revoked state does not relabel it. |
| Revoke A, then attempt a new A effect | Denied with no effect or charge; ordered history agrees. |
| Separate controllers race revoke and commit | Exactly the observed transaction order determines the result; no wall-clock-tie guess. |
| Read A, revoke A, capture A, attempt release | Private capture may exist; new release is denied. |
| Capture A, later read B, revoke B | Earlier A-only capture remains eligible; a later mixed capture does not. |
| Retire/reset, then report a fault in the old epoch | Every still-pending old-epoch capture is blocked; new clean-epoch captures remain independent. |
| Commit, then discover an old-epoch provenance fault | Effect remains an existing fact with disputed origin completeness; no false recall or clean historical certificate. |
| Exact retry after revoke/fault; conflicting retry | Exact retry points to original event and completion, no recharge; conflict creates no effect. |
| New generation for the same logical source | Old captures cannot use the new grant; explicit new input and recipe binding are required. |
| Injected failure between history/effect/quota writes | One rollback leaves no partial history, effect or charge; reopening preserves valid committed order. |
| Corrupt/missing history, artifact source or effect binding | Independent audit reports incomplete or inconsistent evidence, not a safety pass. |
| Deadline equality, late acknowledgment, lost acknowledgment | Inclusive on-time boundary; late/unknown timing is never promoted by a retry. |
| Revoke required source before deadline versus after a missed deadline | First can cancel pending work; second cannot erase the earlier legitimate miss. |
| Revoke collateral source only; reject a difficult task | Task remains in authorized offered-work outcomes and may count as a miss. |
| Same trace under logical positions and elapsed-time scheduling | Results remain separately labeled; scheduled/effective policy delay is retained. |
| Pool eviction, resource exhaustion and unfair warm setup | Every arm's full resources and setup are charged; failures and rejections stay in results. |

The intended deliverable is an auditable temporal contract and tests. It does not prove arbitrary-compromise containment, whole-system availability, optimal scheduling, remote exactly-once delivery, or a genuinely new firewall.
