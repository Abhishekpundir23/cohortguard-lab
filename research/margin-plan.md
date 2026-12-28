# Deadline commitments with dispatch overhead and one hidden delay

28 December 2026. Freeze this plan and the [profile generator](../scripts/margin_inputs.py) before scoring. Use the first 1,024 [store bursts](../evidence/drain/bursts.jsonl) only. File SHA-256 is `54991ee368c21d293c1c0be54c38e8b10a5cf9d9d2125469eb5e798c6ba54e92`. Keep the last 128 for a separate real-time trial.

## Fixed common model

Keep all 19 histories, one nonpreemptive lane, six captured reports, grants, worker epochs, at most one clean retry per collateral denial and tie order from the [serialized store plan](drain-plan.md). Use integer quarter ticks throughout. Scale original costs, events, retry work and deadlines by four. Keep the original promise mask from the full uncharged EDF sequence. Score its members whose complete original read set remains authorized through their own deadline, inclusive. No scheduler sees this future filter. Never remove a scored commitment due to cost or choice of service order.

Cross every burst and history with 14 profiles, in order. Exact reproduces the old schedule without overhead. Plan charges one quarter before each dispatch. The remaining profiles include this same charge and add four quarters to a single service if attempted, original s0 through s5 then recovery r0 through r5. A delayed recovery spends the additional time before recapture. No payload or pass count changes. The broker publishes all changes up to and including dispatch after planning, cancels waiting targets already withdrawn and orders changes before tied operations. Charge once per dispatched action in the work totals. Charge no service to a canceled target. All policies see the current time, grants, planning rate and whether a delay has occurred. Only the broker knows the selected profile and future changes.

## Policies

At each dispatch use the same deadline and index ordering as before. In any Moore–Hodgson scan drop a longest optional job on overload, larger index first on a tie. Repeat until feasible. Removal affects the forecast only. A stale original costs its own validation and a later complete clean retry. The actual lane runs one action, then replans.

- Drain, guard, Moore and anchor use the published algorithms at the post-charge clock with no allowance for future costs. If the old anchor throws because a mandatory prefix alone is late, dispatch the earliest live promised original. Record this fallback. First serves the earliest live promised original whenever possible, otherwise uses Moore. A live promise is a pending original on the fixed list with its full read set currently authorized.
- Priced first runs a count scan of just the live promises, giving set S. A second scan on the full queue requires S. Pick the first retained task or earliest overall when empty. For both scans start at the current clock less the planning charge, then include the charge on each future action including any predicted retry. This avoids charging the first dispatch twice.
- Flat adds four quarters to the starting time of both priced scans until a delay has been observed. It reserves one full delay even in exact and planning-only profiles because the profile is hidden.
- Margin computes S as priced. While the delay is unobserved, the second scan tightens the deadline of each member of S to the later of its completion on the S-only timeline and its deadline less four quarters. Leave other deadlines unchanged. After observing a delay, revert to priced. The aim is to keep all currently feasible promises while withholding only the slack that exists at each deadline.

## Primary comparison and diagnostic selection

Compute the exact offline minimum number of missed protected reports using **all subsets of protected originals**, each in deadline order with known actual service and dispatch costs. Other work can follow and cannot accelerate any member of that subset. Separately count protected jobs that could not finish even first. Compare observed misses and excess above the joint minimum, changes in timely IDs relative to anchor, total timely reports and releases, retries, denials, dispatch charges and realized delays. Report exact and planning-only separately and the six placements of each delay by kind. Give each input combination equal weight. Do not infer production frequencies, elapsed performance or novelty.

Check all services against an independently written simulator and recount the saved orders separately. Select the first qualifying nonzero history and stress profile (s or r) in burst, history, profile order, using a different burst for each family in order.

1. Save if margin misses fewer protected IDs than anchor.
2. Loss if margin misses more protected IDs than anchor.
3. Forced if the joint minimum is positive and margin attains it.
4. Retry if margin incurs the specified recovery overrun and differs from priced in its timely set.

If absent, mark a fallback on the first unused burst with history 1 and s0, or r0 for retry. For each selection run all eight rules at the same history with exact costs and the selected profile. Archive all 64 cases, including failures, using 4 MiB per input, one CPU, 256 MiB and 64 tasks. Independently replay ledger mutations, origins, timing, bytes and grants. Record failures separately from aggregate scores.
