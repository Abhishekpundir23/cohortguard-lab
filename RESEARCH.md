# Research decision: first mechanism rejected as an invention

The follow-up [preservation mechanism](PRESERVATION.md) and [measured comparisons](PRESERVATION_RESULTS.md) are now implemented. The original rejection and prior-art record below remain valid.

Checked 25 December 2026. Target: one report-export server workload. The research question is protection against harmful effects after a worker is compromised, irrespective of whether its attacker used AI.

The first proposed rule was to authorize output against every source the worker could have retained, recheck current authority, and regenerate legitimate jobs in clean workers after a conflict. We implemented and tested this rule. It is conventional conservative information-flow control with transactional release and isolation; a new implementation or name does not make it a new invention.

## Closest prior art

| Work | Relevant overlap | Decision |
|---|---|---|
| [Flume, SOSP 2007](https://css.csail.mit.edu/6.566/2012/readings/flume.pdf) | Untrusted computation with process-level information-flow policy and trusted release | Reject trusted release plus data labels as the invention. |
| [Asbestos, SOSP 2005](https://pdos.csail.mit.edu/papers/asbestos-sosp05.pdf) | Labels and isolated user contexts in servers | Reject request-level isolation as a new category. |
| [Valve, WWW 2020](https://adambates.org/documents/Datta_Www20.pdf) | Workflow taint, network-flow controls and reused-container sanitization | Reject workflow lineage and blocking misuse of otherwise allowed cloud APIs as sufficient novelty. |
| [Speck, ASPLOS 2008](https://www.microsoft.com/en-us/research/publication/parallelizing-security-checks-on-commodity-hardware/) | Defers irreversible output until dependent checks finish | Reject output escrow alone. |
| [RETRO, OSDI 2010](https://dspace.mit.edu/entities/publication/a6088d83-b17c-42f4-afea-42a4ac38e10a) | Dependency-aware selective recovery of legitimate work | Reject selective replay alone. |
| [Dynamic Release enforcement, 2026](https://arxiv.org/abs/2608.09506) | A type system, soundness argument and Rust prototype for changing release policies | Reject dynamic revocation/release policy alone. |
| [Groundhog, EuroSys 2023](https://groundhog.mpi-sws.org/) | Efficient sequential request isolation by restoring clean process state | Cold container startup is too weak a performance baseline. |
| [REWIND, USENIX ATC 2024](https://www.usenix.org/conference/atc24/presentation/song) | Memory/filesystem reset with efficient warm reuse | A future recovery scheduler must account for efficient reset implementations. |
| [FaasCamp, 2024](https://arxiv.org/abs/2408.00957) | Tenant warm pools and secure reclaim-pool sharing | Warm-pool scheduling and secure reuse also have close prior art. |

The cited papers were read as prior art, not installed and benchmarked in this iteration. The local `taint_baseline` is our independently coded reference policy, not a reimplementation or empirical measurement of those systems. Paper results are not directly comparable to this fixture corpus.

## The constraint the prototype exposes

If an untrusted process has read both Alice's and Bob's records, it can place Bob's data into an output labeled as Alice's. Checking the label is insufficient. Without trusted memory isolation or complete data-flow instrumentation, all retained inputs must be treated as possible origins.

That conservative rule also refuses an honest Alice-only output produced by the same mixed worker. This is a real usefulness cost, not a false-positive number to hide. A fresh worker containing only Alice's inputs can complete the report, but process creation/recomputation has a cost. Existing reset and isolation research already addresses much of that tradeoff.

The release rule is compact:

`allow = active_epoch AND known_exposure AND every_possible_source_authorizes_destination AND current_grants AND budgets_fit`

The whole decision and local effect are serialized. Changing the phrasing from label intersection to possible-origin authorization does not change this rule's capability. The comparison intentionally tests that equivalence.

## What remains worth investigating

The remaining candidate problem is **preserving authorized, timely work under changing authority and limited compute**, without weakening the safety rule. When one grant changes, which pending reports are truly affected, and when is it cheaper to retain a compatible worker versus reset and regenerate still-authorized jobs?

This is a hypothesis for further research, not an established empty area. It overlaps dependency invalidation, secure warm pools, checkpoint/restart, online scheduling with cancellations and setup costs. A new mechanism must be specified precisely enough to distinguish it from those methods.

Before implementing a new optimizer:

1. Use the live workload to measure startup/reset, recomputation, memory and commit latency. The current smoke duration is a single functional run and cannot establish those costs.
2. Compare warm reset per job, tenant-sticky pools with earliest-deadline-first scheduling, and conservative reset-on-incompatibility under the same workload and information.
3. Freeze held-out workloads that include both favorable and unfavorable cases: cheap resets, expensive work, frequent revocation, low sharing and mixed authority.
4. Measure authorized on-time completion and per-tenant fairness at equal actual compute/memory limits. Future events must not be visible only to the candidate.
5. Only then design the smallest algorithm that addresses a measured failure of the strong baselines. Reject it if its apparent gain comes from weaker isolation, extra resources, or future knowledge.

The invention target is not satisfied by wrapping existing products. This prototype is the instrument for finding and rejecting weak candidate mechanisms, and a working foundation for evaluating a stronger one. No claim of patent novelty or commercial validation is made.

## Implementation findings from independent review

Review caught mode confusion between protected and negative-control ledgers, retry-ineligible container cleanup, unbounded pipe/header waits, and inherited Docker logging. These were corrected and covered by tests. Docker documents that containers can inherit the daemon's logging driver; the worker now explicitly uses `none`, which is checked through container inspection. [Docker logging configuration](https://docs.docker.com/engine/logging/configure/)

These fixes improve the test boundary. They are ordinary defensive engineering, not the invention we are seeking.
