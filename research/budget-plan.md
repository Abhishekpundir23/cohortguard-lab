# Placement when any queued report can take an extra pass

28 December 2026. Freeze the [1,024 queues](../evidence/budget/queues.jsonl), [generator](../scripts/budget_queues.py) and this protocol in local history before inspecting any outcomes. The previous [single-overrun study](../COVER_RESULTS.md) motivates the comparison. This experiment measures logical deadlines only.

## Common setting

- Use seed 2026122810. Generate distinct six-job suffixes with all three homes and unequal one-to-three-pass tasks. Draw the C deadline from 27, 28, 30, 31 and sort six independently sampled deadlines from 31 through 45. File SHA-256 is `ef1be4b3e7d2e1d8deb28770b9295bf35916b86dee90b1e2f3c8056fdecf3e13`. No queue is shared with the preceding study.
- Keep the [three-worker preparation](ring-plan.md), history order BEA and EAB on homes A, B, E, and the [same controller and recovery](cover-plan.md). At tick 24 choose to mix C into any one slot or restart any one for C. Do not reorder work. Use identical grants, escrow, charge rules, event visibility and one clean same-slot retry after a collateral refusal. One tick to restart, two to load, one per pass and two for bookkeeping after C. A withdrawal precedes same-tick dispatch, read or release. Deadlines are inclusive. Only the store can authorize an effect.
- Score unchanged, then every single withdrawal in tick order from 25 through 45, with source order A, B, E, C at each tick. These 85 branches cover every distinct opportunity to affect timely acknowledgments after dispatch because all deadlines are at or before 45. Later changes could still affect late releases. Deliver selected events after early completion too, without changing acknowledgment times.
- Use seven service profiles, nominal then q0 through q5 in order. Each q profile adds one pass to just that job, including any retry. Compare policies under the same realized profile and event. A single choice per queue and history must cover all seven profiles and 85 branches. Use equal weights for scoring, with no assumptions about real event probabilities.

## Selection and work

Encode timely IDs in offer order, three warmups, focus, q0 through q5. Compare to farthest next use, reusing the worker whose first pending home report appears latest. Require inclusion of its entire timely set **on each matched profile and branch**. Maximize total timely acknowledgments over these 595 combinations. Break ties by preferring reuse to restart, then later first home use, then lower index. The reference wins a tie for the maximum.

Process profiles in the specified order. Drop an alternative on the first missing reference ID. Preserve the first failing profile, event index and missing ID mask for every rejection. Stop when only the reference remains. Exhaust all profiles for any surviving alternatives. Record the number of action forecasts, interval evaluations and branch inclusion checks. Exclude all comparator, verification and held-out computations from the candidate's work. Count a full scan of 42 action forecasts per decision as the unpruned comparison. No elapsed-time inference.

Compare with the following rules under the same tie order.

1. Compare counts only on every modeled combination, maximizing the same total.
2. Require the ID constraint under both rotations and choose one common action maximizing their joint score.
3. Maximize the full total without the preservation constraint.
4. Use the published nominal-only ID rule. For the slack control require ID inclusion both at nominal deadlines and when C and all six job deadlines move one tick earlier for both actions. Both rules maximize nominal totals only.
5. Use farthest next use and reuse the home with the least pending work.

Write every decision to disk before evaluating either of two additional profiles. In `ends` add a pass to q0 and q5. In `middle` add two passes to q3. Keep choices fixed. Verify masks for every action and profile against the independent per-event simulator, including the tightened deadline control. Count additions, losses, unchanged outcomes, identity exchanges and strict opportunities. Preserve null or negative results. Compare all feasible sets for the ID and count controls.

## Selected diagnostic ledgers

In the following order select the first qualifying queue by file index, then history, then indicated profile, then event order excluding unchanged. Exclude previously selected queues.

- **Gain** when the bounded rule adds a timely ID on q0 through q5.
- **Rescue** when the nominal-only rule loses a timely ID on q0 through q5 and the bounded rule loses none.
- **Outside** when the bounded rule loses any timely ID on ends then middle.

If absent, mark a fallback on the first unused queue and first history, respectively q0 with A at 26, q1 with C at 31, or ends with B at 34. Each selected queue runs both histories, nominal and selected profile, unchanged and selected event, all six actions. Use 4 MiB payloads in the one-CPU, 256 MiB, 64-task container. Preserve all 144 diagnostic ledgers, traces, failures and resource counters. Independently replay the authority and timely sets. Keep these examples separate from the scoring grid. Do not infer containment, deployment readiness, novelty or comparative speed.
