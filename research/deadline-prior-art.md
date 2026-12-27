# When does a report count as on time?

27 December 2026. A stored report, a timely acknowledgment and complete evidence of its origins answer three different questions. The [deadline design](temporal-authority-audit.md#deadlines-and-legitimate-work) uses the original successful return observed by the trusted controller as the timing boundary. The following precedents help explain that choice.

| Prior work | Implication for this experiment |
|---|---|
| [gRPC status codes](https://grpc.io/docs/guides/status-codes/) allow a caller to receive `DEADLINE_EXCEEDED` after a successful state change. | Check the store for the effect. Record a late original acknowledgment separately from an absent one. An authority check inside the transaction cannot establish the return time. |
| [Lee et al., RIFL, SOSP 2015](https://web.stanford.edu/~ouster/cgi-bin/papers/rifl.pdf#page=3) persist a completion record atomically with a mutation so a retry can recover the result without repeating the mutation. | Use the original effect sequence for an exact retry. A retry can establish that the effect exists while the original acknowledgment time remains unknown. CohortGuard tests one local store and makes no distributed delivery guarantee. |
| [Pang et al., Zanzibar, USENIX ATC 2019, §2.2](https://www.usenix.org/system/files/atc19-pang.pdf#page=4) preserve causal ordering between permission changes and content versions using a lower bound on permission snapshot freshness. | Here the local ledger orders releases and revocations. A later revocation cannot invalidate an earlier authorized release. Classifying work that never reached the store also requires a trusted record of when the required grant became unavailable relative to the deadline. |
| [Ling, Kıcıman and Fox, NSDI 2004, §§5.2–5.3](https://www.usenix.org/legacy/event/nsdi04/tech/full_papers/ling/ling.pdf#page=9) count timely completions against offered load. In their closed-loop benchmark, fast rejections let clients offer requests faster. | Keep each offered recipe in the denominator once, including rejections. Report admitted work separately. For a future comparison, replay the same independently timed arrivals under every policy so a quick refusal cannot change the workload. |

## The distinction to test

Consider a report that requires only grant A. A worker also read B before capturing the report. If B is revoked while A remains valid, the captured copy must stay private, yet a fresh worker can still compute the report from A. Failing to deliver it on time costs a legitimate completion. Revoking A before the deadline while the report is pending can instead cancel the work. Revoking A after the deadline cannot erase a miss. The evaluator needs the trusted recipe and the captured exposure set to tell these cases apart.

These examples justify a correctness test. They establish no new scheduling or authorization primitive. A useful next question is whether a policy can recognize a still-recoverable report early enough to improve verified, timely completions over reactive repair, source affinity and deadline ordering under equal resource limits.
