# Can worker placement prevent late recovery?

27 December 2026. **The proposed rule saved reports in individual cases, but its advantage reversed when the withdrawal moved later.** Keep the simpler rule as a control. The evidence does not justify moving this candidate into a wall-clock comparison.

The [preceding real-process experiment](BASELINE_RESULTS.md) found that only four of 39 retries met the conservative deadline rule. This follow-up changes **one decision** before any permission change. Which warm worker should receive an unfamiliar source? It uses synthetic clocks. A separate check exercises real report computation, private capture and SQLite release.

## A placement that helps and hurts

Workers 0 and 1 have already served sources A and B separately. At tick 8, a new C report is due at 11. Three other reports are ready, in earliest-deadline-first (EDF) order. They require A, A and B and are due at 17, 18 and 18. One warm scan takes a tick. Keeping the worker needed next clean would put C with B. The [new rule](scripts/placement_policy.py) puts C with A. It makes the **same choice** before each of these events.

| Permission event | C with A | C with B | Difference |
|---|---:|---:|---:|
| None | 6 | 6 | 0 |
| Withdraw A at tick 10 | 3 | 4 | −1 |
| Withdraw B at tick 10 | 5 | 2 | +3 |
| Withdraw C at tick 15 | 4 | 5 | −1 |

Counts include both warmups. In [the two B-withdrawal traces](evidence/placement/raw.zip), cases 008 and 009, placing C with A allows C and both A reports through by ticks 11, 14 and 15. On the B worker, C's first release is denied because B was withdrawn during the scan. A clean copy is authorized at 15. The A reports finish at 18 and 19. All three miss their deadlines. The B report itself is withdrawn in either case.

## The rule and its limits

The scheduler sees the two resident sources, the new report and the ready EDF queue, including service estimates and deadlines. It has no input for a future offer, event target or event time. It makes a single choice between sharing worker 0 and sharing worker 1. The broker owns withdrawal delivery, source reads, capture, release, accounting and retry. The independent [event simulator](scripts/placement_oracle.py) also evaluates resetting either worker before C. Every rule has the same four possible actions. Dedicated affinity chooses a reset, while the candidate always shares.

For each possible partner X, the rule counts two costs in reports.

1. **Reload loss.** If C is withdrawn, X's worker must be reset before the next X report. Find the first X use in the ready queue. From that point on, count warm completions that would miss their deadline after a three-tick delay.
2. **Retry loss.** If X is withdrawn while C runs, omit the canceled X reports. Count C and the remaining warm completions that a four-tick clean retry would move past their deadlines.

In either count a nominal finish F, deadline D and delay H contribute one when `0 <= D − F < H`. Minimize `2 × reload loss + retry loss`. The two reload terms reflect two possible windows for withdrawing C. Only the earlier window forces a retry of C when X is withdrawn. This is equal weighting of seven scripted branches, with no estimate of production probabilities. Ties protect the first needed resident source. The [screen](scripts/placement_screen.py) checked every predicted difference against independent transitions in all seven branches.

For equal reload costs, protecting the first needed input is already optimal for the post-release C withdrawal alone. Losing the source needed later delays a subset of the other placement's queue. Adding the retry term can break a tie, or in a longer queue it can justify accepting a reload loss. A simpler rule, **reload first**, compares reload loss, then retry loss only on a tie. With three pending reports both sources must appear, so the difference in survivor retry losses is at most two. That cannot outweigh a one-report reload disadvantage with weight two. At equality the tie rule still protects the first need. With four pending reports three surviving jobs can now cross a deadline.

## Exhaustive checks on two small grids

The three-report grid covers 11,520 queues. It includes every binary source order using both residents, all one- or two-pass combinations, every nondecreasing deadline tuple from 14 through 21, and C deadlines 11 or 14. After observing the match to reload first, we explored 9,240 four-report queues with the same deadline range and one pass each. Both grids check all six label permutations and count each queue once. The longer grid and the selected examples are exploratory.

Each queue sees unchanged grants, each single withdrawal at tick 10, and each single withdrawal at tick 13. Those seven branches define the objective. The last three move each withdrawal to tick 15. The resulting credits below count every offer, including two common warmups, cancellations and late work. The shifted checks share the same queues. They are a timing sensitivity check.

| Rule | Three, modeled | Three, shifted | Four, modeled | Four, shifted |
|---|---:|---:|---:|---:|
| Offered | 483,840 | 207,360 | 452,760 | 194,040 |
| Weighted losses | 340,004 | 156,212 | 319,884 | 149,176 |
| Reload first | 340,004 | 156,212 | 319,748 | 149,364 |
| Protect next use | 338,796 | 157,056 | 318,768 | 149,372 |
| Protect smallest individual slack | 338,092 | 157,680 | 318,768 | 149,372 |
| Protect smallest slack after earlier work | 333,852 | 156,260 | 314,796 | 151,164 |
| Protect most queued jobs | 333,004 | 157,440 | 315,856 | 151,904 |
| Protect most queued work | 333,596 | 158,144 | 315,856 | 151,904 |
| Reuse most recent | 332,652 | 154,528 | 312,532 | 150,638 |
| EDF with dedicated affinity, reset oldest | 262,648 | 112,428 | 240,594 | 102,654 |

**Three pending reports.** All 11,520 choices matched reload first. Versus next use, the candidate won 1,044, tied 78,552 and lost 1,044 of the modeled queue/event pairs. Larger wins gave it 1,208 additional credits. At tick 15 it lost 844 credits relative to next use.

**Four pending reports.** The candidate diverged from reload first on 136 queues. It won 136, tied 64,136 and lost 408 modeled pairs, with a net gain of 136 credits. The shifted pairs yielded 24 wins, 27,584 ties and 112 losses, a net loss of 188 credits. Weighting all ten branches equally would put it **52 credits behind** reload first. In the four-report example A, A, A, B with deadlines 14, 18, 19, 19 and C due at 11, choosing A gains one across the seven modeled branches and loses two across the three later ones.

The [three-report](evidence/placement/three/summary.json) and [four-report](evidence/placement/four/summary.json) summaries include pair counts, separate windows, the other affinity eviction, both one-cost controls and both priority orders. Removing both modeled collateral costs leaves next use as the tie rule. This control changes scheduling only. Warm keys already reveal all exposure identities here, so it cannot establish the value of separately tracking provenance. The [recount](evidence/placement/recount.json) also found 1,054 three-report and 756 four-report queues where at least one proactive reset beat the best sharing action across the seven modeled branches. That comparison uses the better reset in hindsight.

The results reject a general timing advantage for the chosen weights. No wall-clock costs for deciding or estimating were measured. The fixed costs and windows favor the mechanism on its own objective. No novel firewall, containment guarantee, deployment readiness or [Groundhog speedup](PRESERVATION_RESULTS.md#groundhog-reproduction) follows.

## SQLite checks with real bytes and scripted time

The [fixture](scripts/placement_fixture.py) ran all four actions for each of ten event schedules on both example queues. Rules that choose the same action share that deterministic outcome. These 80 cases do not multiply by the number of policies. Each case uses fresh grants, two in-process caches, independent worker epochs, 4 MiB per resident source, one active scan and an empty SQLite store. All arms use the same tenant and sink, 100,000 bytes and ten effects per generation, no expiration, the same immutable escrow, and one immediate clean retry in the same slot only for collateral denial. The release gate rechecks every captured source.

Startup or reset costs one tick. Loading a source costs two. Warmups finish at 4 and 8. The new report takes one pass after loading, and recording its disposition costs two ticks before the remaining queue proceeds. Each resident's reports use its original slot. Reset and reload if that slot has lost its resident or contains a withdrawn generation. Equal-time withdrawals run first. Deadline ties count only with an authorized original acknowledgment strictly before any applicable scheduled withdrawal. There is no delivery lag in this clock.

[Independent replay](scripts/placement_replay.py) verified the event order, source-dependent payloads, captured origins, grant charges and original acknowledgments. Across [520 offers](evidence/placement/replay.json) it found 432 authorized releases, 311 on time and 121 late. All six clean retries released legitimate work late. Of the remaining 88 offers, 72 were already withdrawn at selection, two lost permission before a read and 14 lost it during processing. No unauthorized insertions were found. The [218 Linux tests](evidence/placement/linux-tests.log) passed separately.

The first batch peaked at 169.68 MiB. Its controller clock closed over the service and kept old caches alive until cyclic collection. A [lifetime test](tests/test_placement.py) checks that a retained clock no longer keeps a finished case's payload alive. An intermediate fix left a stale clock reference in trace serialization and exited after the first ledger. The [archive](evidence/placement/raw.zip) preserves that incomplete attempt, including its error log, separately from both complete batches. The corrected batch peaked at 33.36 MiB. All 80 ledgers and all 80 traces matched the first batch byte for byte. We count them once.

Each batch ran in one Linux arm64 container with a one-CPU quota, a 256 MiB limit and 64 tasks allowed. Whole-group CPU through the terminal sample rose from 30.56 to 38.29 seconds. The corrected run overlapped a host-side logic screen. These are single batch observations with no inference about speed. This exercise uses real data processing on synthetic inputs, without process isolation between the two logical slots.

## Reproduction

The [initial implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/757b05bf6f9c234f05587ccaf6190eac9c641eae) and [revised implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/618d9c4795a9d261a6d00d0e33e33bab94b2a50a) leave the earlier measured modules unchanged. See the [environment record](evidence/placement/environment.json) for exact commands, digests, the failed version and container limits. Use Python 3.12 and SQLite JSON support in the publication checkout. Replay and regenerate the deterministic scores without Docker.

```sh
set -e
d=evidence/placement
out=$(mktemp -d)
python3 -B -m zipfile -e "$d/raw.zip" "$out"
for batch in original corrected
do
  python3 -B -m scripts.placement_replay "$out/$batch/run-001" > "$out/$batch.json"
  cmp "$out/$batch.json" "$d/replay.json"
done
python3 -B "$d/check_rows.py" > "$out/recount.json"
cmp "$out/recount.json" "$d/recount.json"
python3 -B -m scripts.placement_screen --length 3 "$out/three" > "$out/three.json"
python3 -B -m scripts.placement_screen --length 4 "$out/four" > "$out/four.json"
for size in three four
do
  cmp "$out/$size.json" "$d/$size/summary.json"
  gzip -dc "$d/$size/rows.csv.gz" > "$out/$size.saved.csv"
  gzip -dc "$out/$size/rows.csv.gz" > "$out/$size.replay.csv"
  cmp "$out/$size.saved.csv" "$out/$size.replay.csv"
done
python3 -B -m unittest discover -s tests -v
```

Each [three-report row](evidence/placement/three/rows.csv.gz) or [four-report row](evidence/placement/four/rows.csv.gz) records the ready queue, loss counts, every rule's choice and all four action outcomes. Read each space-separated action vector as unchanged, then A, B, C withdrawn individually at 10, then at 13, then at 15. The [research note](research/placement-prior-art.md) gives precedents and the remaining question.
