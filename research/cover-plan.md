# Preserving individual reports when permissions change

28 December 2026. Commit this plan, the [input generator](../scripts/cover_queues.py) and the [actual queues](../evidence/cover/queues.jsonl) before inspecting any outcomes. This is a new synthetic test of a decision rule motivated by the [three-worker comparison](../RING_RESULTS.md). It is separate from any subsequent wall-clock trial.

## Fixed inputs

- Use the two previously matched histories in order, BEA then EAB, with warm homes A, B, E. Each worker previously read and evicted another pending source. Refresh in home order. Decide at tick 24 before C. Use the same grants, epoch reads, escrow, publication order, cancellation and one same-slot clean retry for every action. Restart costs one, loading two and each pass one. Bookkeeping after C costs two ticks. A withdrawal precedes all same-tick operations, and an acknowledgment exactly at its deadline counts.
- The seed is 20261228. Freeze 512 five-report queues then 512 six-report queues after C. Sample home assignments, passes 1–3, C deadline from 27, 28, 30, 31, and independently sampled sorted suffix deadlines from 31 through 47. Require all three homes, unequal work and no duplicate queue within a length. File SHA-256 is `504d99b9629ceec768c3fc401c83d28134606db5a073c4d99b4e057b81884d71`.
- For every queue and history score six fixed placements, mixing C into each slot or proactively restarting any one for C. Enumerate unchanged then a single withdrawal for ticks 25 through 45, within each tick in grant order A, B, E, C. A withdrawal after completion leaves earlier results intact. Treat all 85 branches equally as a design choice. Never reveal a realized event to any rule.
- Freeze decisions using estimated work. Evaluate the same 85 branches again with one hidden additional pass on q0 for every placement. Extra work on an offer is incurred only if it executes, including upon retry. The scheduler never sees this perturbation. Do not refit.

## Rules and evaluation

The reference reuses the worker whose home first appears latest in the suffix. Encode timely report IDs as bits in offer order, warm0 to warm2 then focus then q0 onward. For every possible withdrawal and unchanged permissions, the candidate must include every timely reference ID. Among eligible actions choose the largest sum of timely counts over the 85 branches. Prefer mixes to restarts, then later first use, then lower slot index. This keeps the reference if there is no strict gain.

Compare with the same maximization subject only to counts never decreasing per branch, the best single action meeting the ID constraint under both histories (maximize the joint sum), and unconstrained maximization. Include the reference, mixing with least pending home work, and the previous nine-branch ring policy. Apply the tie rule throughout. No policy controls the store.

Test grouping event times by the first affected check on the unchanged path. Require every nominal forecast mask to agree with an independent per-event transition simulator. Preserve raw masks for all actions under both service profiles. Report timely additions and missing IDs separately, including equal-count exchanges, unchanged outcomes, strict opportunities and any lost IDs under slower service. Preserve a null result. No broad guarantee follows from the sampled queues, the event window or one perturbation.

## Selected diagnostics

Take the first qualifying queue in file order, then history order, then event order excluding unchanged. Exclude previously selected queues. Choose in this sequence.

1. **Gain** when the candidate adds at least one nominal timely ID.
2. **Swap** when the count-constrained rule loses any nominal reference ID.
3. **Drift** when the candidate loses any reference ID under slower service.

If a condition is absent use the first unused queue, first history and A at 26, C at 31 or B at 37 respectively. Mark these fallbacks. For each selected queue run both histories, both actual service profiles, all six actions and both unchanged and the selected withdrawal. Reconcile all 144 cases using 4 MiB inputs, real report computation and read-only SQLite replay. Use one CPU, 256 MiB and a maximum of 64 tasks in the existing isolated Linux container. Preserve unsuccessful attempts and report these selected examples separately from the full logical grid.
