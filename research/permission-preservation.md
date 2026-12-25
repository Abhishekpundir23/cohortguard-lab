# Preserving useful server work when authority changes

Research checked 25 December 2026. The implemented objective and current benchmark scope are specified in [PRESERVATION.md](../PRESERVATION.md); they strengthen this initial proposal with measured reset costs and shared repair. This note proposes a narrow experiment, not an established novelty claim. The subject is one sequential report/export worker with a trusted input broker, immutable output escrow, and an independent transactional release gate. The worker can retain data and lie about the source of its output. No classifier is allowed to infer a smaller origin set.

## Decision

Implement and test **reset-boundary placement that minimizes worst-case collateral recomputation after one unknown source revocation**. The distinguishing quantity is not all lost computation: tasks whose required source is revoked are legitimately canceled. The objective counts only work that remains semantically authorized but whose existing output is unusable because its worker had also seen the revoked source.

The proposed claim is deliberately narrow:

> For a known finite task queue in a fixed order and a fixed reset budget, this optimizer chooses clean-reset boundaries to minimize the largest amount of otherwise-authorized recomputation caused by revoking one source, using conservative capture-time exposure labels.

The experiment can establish whether this objective is useful. It cannot establish that nobody has formulated an equivalent problem, that exhaustive enumeration is a new algorithm, or that the result is a general firewall. Generic minimax optimization, selective replay, data-flow labels, output escrow, and checkpoint placement all have extensive prior art.

## What existing work already establishes

| Primary source | Relevant existing idea | Implication for this prototype |
|---|---|---|
| [Groundhog, EuroSys 2023](https://groundhog.mpi-sws.org/) | Restores a clean process snapshot between sequential FaaS invocations. It relies on one invocation per container at a time and no legitimate cross-invocation retained state. | Measure a real warm reset baseline; do not substitute cold Docker startup or a zero-cost model and call it Groundhog. It supplies isolation, not our application-specific commit/revocation adapter. |
| [REWIND, USENIX ATC 2024](https://www.usenix.org/conference/atc24/presentation/song) | Resets memory and filesystem state between requests, using kernel snapshot support and memory reuse. | Reset cost and memory footprint must be measured, and filesystem/output routes must be covered. |
| [FaasCamp, 2024](https://arxiv.org/abs/2408.00957) | Extends tenant warm pools with a securely restored reclaim pool and learns an eviction policy. | Tenant affinity, warm pools, and secure reuse are established competing designs. |
| [RETRO, OSDI 2010](https://dspace.mit.edu/entities/publication/a6088d83-b17c-42f4-afea-42a4ac38e10a) | Uses an action history graph and semantic predicates to selectively re-execute actions influenced by an intrusion while preserving legitimate work. | Selective replay and the distinction between coarse dependencies and semantically affected work are not new. Unlike retrospective repair, this prototype keeps uncommitted bytes behind a release gate. |
| [Tachyon, SoCC 2014](https://people.csail.mit.edu/matei/papers/2014/socc_tachyon.pdf) | Uses lineage, checkpoint placement, and resource allocation for bounded recomputation. | Recovery frontiers, DAG checkpoints, and resource-aware replay are not new. Source authority invalidation is a different loss model, but requires direct comparison rather than a novelty assertion. |
| [Energy-Aware Fault Tolerance, ICCAD 2003](https://cecs.uci.edu/~papers/compendium94-03/papers/2003/iccad03/pdffiles/03c_4.pdf) | Chooses checkpointing and execution settings to satisfy deadlines under bounded faults, balancing checkpoint cost with repeated execution. | A reset-versus-replay tradeoff under a worst-case event budget is old. The proposed source-specific collateral-loss function is the distinction to investigate. |
| [Thoth, USENIX Security 2016](https://www.usenix.org/conference/usenixsecurity16/technical-sessions/presentation/elnikety) and [paper](https://aasthakm.github.io/files/sec16-thoth.pdf) | Tracks policies across processes and data conduits. Its retrieval example restarts a front end between users, and discusses caching intermediate results with policy attached. | Policy-aware cached results and process taint reset are existing mechanisms. |
| [SHAI thesis, chapter 4](https://publikationen.sulb.uni-saarland.de/bitstream/20.500.11880/29516/1/elnikety-thesis.14.07.pdf) | Combines offline flow analysis and runtime capability checks; unpredicted behavior falls back to checks. It uses lightweight contexts for reset, and does not lower a task's taint while retained data may remain. | Scheduling or predictions may improve performance; they cannot grant permissions or erase provenance. |
| [Authorization Policies for Materialized Views, SEC 2012](https://dl.ifip.org/db/conf/sec/sec2012/BahloulCH12.pdf) | Derives controls for materialized results from controls on source relations. | Caching a report fragment does not make its authority independent of its inputs. |
| [Robust scheduling, Annals of Operations Research, 2019](https://link.springer.com/article/10.1007/s10479-019-03263-6) | Optimizes worst-case regret for deadlines under uncertain processing times. | Minimax scheduling and exact branch-and-bound methods are established; changing the uncertainty to a source revocation is an application-specific proposal requiring further research. |

These sources constrain claims; their published performance numbers are not our measurements. The targeted search did not identify this exact collateral-loss formulation, but absence from a bounded search is not evidence of unique invention. This was not a patent clearance search.

## Two dependency sets, with different jobs

For task `j`, retain a trusted immutable task specification with its required input sources `S[j]`. This is the semantic recipe: it determines whether the task can still be executed under current authority. It must come from the trusted coordinator, never an untrusted worker's self-report.

For each output artifact `a`, record `E[a]`, the conservative union of every source delivered to its worker epoch before the complete artifact was captured. This controls whether the already-produced bytes may be released. A malicious worker could have used any source in this set, even when the recipe did not need it.

These sets must not be substituted for one another:

- If a revoked source is in `S[j]`, the task is canceled under the strict revocation semantics used here. Re-running it is not authorized.
- If the source is absent from `S[j]` but present in `E[a]`, the task remains authorized, but its old bytes cannot be released. Recompute from a clean worker with only authorized recipe inputs.
- If it is absent from both, the immutable artifact can survive. Recheck all of its current source authority at commit.

A report that requires all of its fragments cannot be reported successful after dropping a required revoked fragment. The workload must either consist of independent reports/fragments or explicitly define optional results. Count canceled work separately from preserved legitimate completions.

## Why capture time matters

A trusted escrow copies complete immutable bytes before the worker receives the next input. Those bytes cannot depend on later input. Therefore they need not inherit exposure that happens after capture. For example, an Alice fragment captured before a Bob read can survive Bob's revocation; an Alice fragment captured after the Bob read cannot be treated as Alice-only.

This is a causal fact, not a new taint rule. It needs a real protocol: serialized input delivery and output capture; complete framing; no concurrent uncontrolled input route; immutable monitor-owned bytes; and authority checks at the effect linearization point. A worker-provided timestamp, request ID, or dependency list does not establish it. The epoch may be retired after capture without destroying the safety of already-owned immutable artifacts; retiring it must prevent new captures. The gate should not re-read mutable worker memory.

Unknown exposure rejects release. Capturing a prefix of arbitrary malicious output and later relabeling it as a useful fragment is not allowed. Each fragment boundary must be a trusted protocol boundary with its own immutable artifact binding.

## Exact finite objective

Let the known ordered tasks be `1..n`. A partition `P` chooses at most `B` clean epochs. For task `j`, let `start_P(j)` be the first task in its epoch, and define the artifact's exposure as:

`E_P[j] = union(S[k] for k = start_P(j)..j)`

This equation applies to the sequential fixture where each task receives only its recipe inputs and emits one artifact before the next task. More complex live traces must use observed broker exposures instead.

Let `c[j]` be the measured or explicitly modeled clean recomputation cost. For a possible revoked source `g`, define:

`L_g(P) = sum(c[j] for j if g in E_P[j] and g not in S[j])`

Choose:

`P* = argmin_P max_g L_g(P)`

subject to the reset budget, initial current-authority feasibility, and any stated deadline constraints. Ties can minimize total reset cost and then use a deterministic boundary order. The single-source event is unknown when the partition is selected. This is a bounded robust optimization objective, not an attack predictor.

An exact small-instance reference can enumerate all boundary subsets with at most `B-1` cuts. A larger planner can retain Pareto-optimal vectors of cumulative per-source losses. Do not use a scalar best-prefix dynamic program without a proof: source losses accumulate across segments, so minimizing the maximum individual segment loss is not equivalent to minimizing the maximum accumulated loss for a source.

```text
best = None
for cuts in feasible_boundary_subsets(known_queue, reset_budget):
    debt[source] = 0
    exposure = empty
    for task in known_order:
        if task starts a new epoch: exposure = empty
        exposure |= trusted_inputs[task]
        for source in exposure - trusted_inputs[task]:
            debt[source] += recompute_cost[task]
    candidate = (max(debt, default=0), reset_cost(cuts), cuts)
    keep lexicographically smallest candidate
return best.cuts
```

This is deliberately ordinary exact enumeration for a new candidate objective. A correctness proof that it finds the best enumerated feasible partition does not prove that the objective optimizes real availability. Actual completion, replay cost, reset latency, storage, and planning time still have to be measured.

## Baselines and counterexamples that matter

All protected arms need the same authoritative source grants, immutable capture granularity, release gate, synthetic workload, and event schedule. Otherwise a preservation gain could merely be a finer checkpoint interface given only to the candidate.

1. Real Groundhog reset after each task, with the same escrow and application-level revocation gate. This has zero collateral exposure in the simple one-task-per-clean-epoch model. If its reset cost is cheap, it may win outright.
2. Real warm clean process/fork or reset baseline that is reproducible on the available machine. Name the implementation accurately; this is not Groundhog if upstream cannot run.
3. Fixed-size batches, several batch sizes, using the same number of resets where feasible.
4. Source/tenant-sticky execution with earliest-deadline-first within the allowed scheduling rule. Reordering changes the experiment; report this arm separately from fixed-order partition optimum.
5. Reactive reset on authority conflict, retaining all still-authorized sealed artifacts.
6. Candidate exact partitioner, plus a no-sealing or no-planner ablation if useful.
7. A clairvoyant bound that knows the actual future revoked source/event, clearly separated from an exact optimum over only the queue currently known. Those are different oracles.

Required negative/favorable cases: one source for every task (collateral debt must be zero); disjoint inputs with late revocation; skewed expensive tasks; no revocation; uniformly cheap computation; cheap resets; repeated changes; authority events before capture, between captures, and racing commit; unknown provenance; task relabeling; same ID regrant; and retirement followed by an artifact retry.

Do not force a win by imposing an arbitrary reset-count limit only on Groundhog. Report the Pareto curve of resets, actual wall time, CPU, peak memory, escrow bytes, and authorized on-time commits. Charge the candidate's planner and storage overhead. Under a common budget, fewer resets can permit more useful work, but that empirical tradeoff is the intended result to test, not a premise.

The simple objective assumes artifacts are still pending at revocation. Already committed effects cannot be recalled. The first fixture may deliberately hold a batch behind a commit barrier, but it must say so. An online scheduler must replan using only arrivals and policy changes already observed; a queue known in advance does not license visibility into future external arrivals or revocations.

## Safety and evaluation limits

The input broker, escrow, reset primitive, grant database and sink adapter are trusted. The worker is not. Source-set enforcement provides a confidentiality/authorization boundary for the modeled routes, not mathematical correctness of a report. An independent expected-result oracle should check legitimate fixture output separately. Scheduling cannot make an arbitrary compromised worker compute faithfully.

Reset safety and release safety are different obligations. A correct reset does not re-authorize a revoked source; a valid artifact cannot restore an old grant. Bind artifacts to immutable input versions, recipe identity, destination, and authority generations, and recheck current policy atomically with the local effect. Reissuing a grant with the same text must not silently revive artifacts bound to an older generation.

The credible deliverable is an executable narrow hypothesis with a novelty ledger, exact reference, real reset attempts, strong fair comparisons, and null results retained. The claim of a genuinely new invention remains open until the precise formulation and performance advantage survive deeper prior-art and independent scrutiny.
