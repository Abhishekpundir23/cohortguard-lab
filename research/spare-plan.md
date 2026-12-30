# One independently prepared report

Frozen 30 December 2026 before computing outcomes. Development screen and bounded correctness diagnostics only. Parent `eee7336b4c373ea99440d807621601316202d5f8`. The 128 reserved queues stay closed.

## Question and related work

Can a spare avoid a late recovery without taking away another timely authorized delivery? First compare the obvious alternative of avoiding unnecessary input altogether.

- [Devriese and Piessens](https://lirias.kuleuven.be/retrieve/dae8f13d-7257-49ef-9e5d-1d91360d577b) already run separate executions with different input access. This fixture inherits no noninterference guarantee.
- [Nait-Bahloul et al.](https://dl.ifip.org/db/conf/sec/sec2012/BahloulCH12.pdf) derive policies for materialized views. Here every concrete copy carries its own observed reads through release.
- [Amsterdamer et al.](https://arxiv.org/abs/1101.1110) explain why aggregate values complicate provenance. A contributor to a required aggregate cannot be dropped.
- [Horvitz](https://erichorvitz.com/cc_aij_horvitz.pdf) studies proactive computation during idle time. Measure the cost of speculation even when nothing changes.

These precedents rule out broad novelty claims. The specific test is to filter alternative preparations by set inclusion of timely deliveries across possible withdrawals before choosing a copy.

## Inputs and enforcement

Use only the first 1,024 queues of [the seeded generator](../scripts/drain_inputs.py). Run the full cross product of the two profiles and three preparation windows in [spare_inputs.py](../scripts/spare_inputs.py). Ignore nominal service labels, keeping the existing pass counts and deadline labels. Each burst has six reports A through F. Two start with an X scan, two with Y and two with neither. All need their own target. In the incidental profile X and Y add nothing to the output. In the required profile the lowest index reading each of X and Y must include that source's one-pass aggregate in the report as context. Other context is null. A trusted recipe check must reject missing mandatory inputs. No spare or repair for a mandatory read.

Every arm gets the same grants, source pool, one spare slot, up to one recovery per original, ability to retain all copies (at most ten artifacts), serial FIFO lane and publication barrier. Compute six originals then at most one independently captured target-only spare in a fresh worker epoch. A selection sees jobs, profile and window only. Never change the provenance of a stored copy. Publish the entire withdrawal string in order before any attempt. The controller alone decides release using current grants. Submit all reports by earliest deadline then index, preferring a prepared spare unconditionally. After this sweep, retry every collateral refusal in the same order using a fresh target-only epoch. An absent target or mandatory input ends that report. Finish all late work.

Primary histories, equally weighted, are unchanged, X, Y and both in that order. Separately report stress histories pairing either auxiliary with each of six target withdrawals. No fitted probabilities. These histories provide no information about prevalence.

## Frozen logical costs and scoring

Use [the timing pilot](../evidence/calibrate/summary.json) and [integer constants](../scripts/live_inputs.py) in nanoseconds. Price each target build including capture like a clean rebuild (85,026,667 / 149,408,167 / 214,803,500 for one / two / three passes). Approximate each extra auxiliary read at 65,000,000 from the marginal scan cost. Charge every build including unused originals. The common reference P is all six originals including four auxiliary reads. P excludes common pool and grant setup. The extra window W is 100, 160 or 225 ms. Eligibility requires an incidental auxiliary read and a target build costing at most W. Charge no extra planning time in the model, an optimistic assumption to check against Linux measurements.

After the barrier, begin at INIT 7,917 plus 4,019,333 per withdrawal. Every attempt pays CHOOSE 5,000 and either COMMIT 6,568,334 or REFUSAL 378,750 plus RECORD 458. Add the full build cost on retries. D equals (label − 3) times (CHOOSE + COMMIT) for labels through 16. Otherwise use (label − 11) such slots plus the two-pass build cost.

1. With preparation slack all wait until P + W. Score each authorized commit completed by P + W + D inclusive. Also count the serial resources consumed including preparation, excluding idle time.
2. For sensitivity to charging every build against deadlines compare actual modeled preparation plus post-barrier completion to P + D. This removes all idle time, gives isolation credit for cheaper preparation and preserves event order. It is a second accounting convention on the same work.

## Choices and failure conditions

- Isolated omits every incidental input on the first pass. Reactive retains mixed originals and prepares no spare.
- Earliest selects the eligible report with least D. Longest prioritizes most passes. Last start minimizes D minus build and successful attempt costs. Break ties by D then index.
- Alphabetic takes the first eligible index. Also evaluate all 720 fixed priority permutations in the screen. Pick a single hindsight best on pooled primary barrier credits, breaking ties lexicographically. Use that same order for both clocks and stress. This gives fixed selection the advantage of development results.
- Paired forecasts reactive service and each eligible spare across the four primary histories using the barrier clock. Reject a spare if it loses any timely reactive ID in any of those histories. Maximize total new timely IDs, breaking ties by cheapest build, D and index. Abstain unless there is a strict gain. Freeze that decision for stress and charged scoring too.

Report counts, per-ID gains and losses against reactive, preparation and total work, decision differences and unchanged costs. Treat a primary loss for paired as an implementation failure. Do not advance the mechanism as a practical winner if it fails to beat isolation and the strongest simple rule on both clocks, or if timely reactive IDs are lost. Retain adverse results and stress failures. Independently reconstruct each variant's logical outcome.

## Real diagnostic

Run the [frozen eight blocks](../evidence/spare/cases.jsonl) with seven arms each, including alphabetic. The best permutation is a retrospective screen control only. Use the prior pinned offline Linux container with one CPU, 256 MiB and 64 tasks. Retain eight 4 MiB synthetic sources per case. Record real planning, pool, capture, scan, publication and release times, CPU, ledger size and batch memory peak. Record any spare preparation beyond W, without changing the case. Do not rank wall times. This diagnostic neither enforces a real window nor overcomes the previous 6% repeatability requirement.

Independently replay the registered grants, reads, complete bytes, epochs, withdrawals, denials, effects and exact authorized set for each ledger. Fail on incomplete evidence, extra, duplicate, missing or forbidden effects, inconsistent service order, resource failures or a model disagreement. Preserve failures. These are honest in-process computations with a real store, outside any claim of containment or live performance.
