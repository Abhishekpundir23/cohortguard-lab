# Auditing a report after its permissions change

27 December 2026. The [temporal audit experiment](temporal-authority-audit.md) asks whether a reviewer can reconstruct the authority for each report at the moment the local store accepted it. Earlier work already covers replaying authority, ordering permission changes and reasoning about missing evidence. This experiment can establish correctness for a particular report workflow. The sources below give no basis for claiming a new authorization primitive.

## What the record can establish

**Policy evaluation and stored effects.** [Open Policy Agent decision logs](https://www.openpolicyagent.org/docs/management-decision-logs) can record the input, policy revision, decision ID and returned result. A returned decision alone leaves open whether an application actually stored a report. [Rampertab’s October 2026 proposal](https://datatracker.ietf.org/doc/html/draft-rampertab-audit-agent-authority-history-00) goes further by specifying replayable grants, revocations, admissions and refusals. It is an individual Internet-Draft with no standards status. CohortGuard trusts its local monitor and store. Its mutation history alone cannot establish which requests were refused or detect a coordinated rewrite of history and data.

**Order and time.** [Zanzibar, USENIX ATC 2019](https://www.usenix.org/system/files/atc19-pang.pdf) binds content versions to a lower bound on the freshness of subsequent permission checks. That distributed protocol addresses causal ordering across services. Here [SQLite serializes writers](https://www.sqlite.org/isolation.html), and a [read transaction](https://www.sqlite.org/lang_transaction.html) lets the auditor inspect one consistent snapshot. The experiment should verify that the effect, quota charges and sequence record survive or roll back together. A sequence orders local mutations. It cannot establish when an external revocation request arrived, whether a physical commit beat an expiry instant or how the design scales across replicas.

**Incomplete evidence.** [Garg, Jia and Datta, CCS 2011](https://people.mpi-sws.org/~dg/papers/ccs11-policy.pdf) describe auditing partial logs and retaining unresolved policy conditions for later evidence. This distinction matters when a tracking fault becomes known after a release. The discovery establishes when confidence changed. The fault may have started earlier. A disputed report warrants investigation, while the record alone cannot establish that an unobserved source actually influenced its bytes.

## A discriminating test

Start two runs with the same grant and captured report. In the first, commit the report and then revoke the grant. In the second, revoke first. Both runs end with the grant revoked. The first must retain one historically authorized effect, and the second must have no effect or charge. An exact retry in the first must identify the original effect without charging again.

Then record a tracking fault for the first report’s worker epoch. The controller should block pending releases from that epoch and leave unrelated epochs alone. The audit should retain the earlier effect in its results and mark its origin evidence disputed. A missing history record or mismatched artifact binding should instead fail the consistency check.
