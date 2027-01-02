# When can pausing a report save a deadline?

**Three of Guard's ten missed customer deadlines were recoverable in a
fixed-duration replay. None was recoverable by interrupting a computation
already in progress.** The opportunity was to postpone work at a call
boundary and choose when to resume. Resuming immediately after the next
reply saved none of the ten. These are hindsight estimates. No new
deadline was measured.

In a separate functional check, seven proposed moves across three rules
produced all 42 expected reports with their original bytes and permissions.
When the paused customer's grant was withdrawn, all seven affected
reports were withheld and the other 35 arrived.

## What was actually blocking service?

The [previous Linux trial](PENDING_RESULTS.md) allowed one report to
run to completion while a permission change was pending. The publisher
could finish first. Using its visibility timestamp, we measured the
remaining interval until that report's reply. We kept [all 350 requests](evidence/pause/rows.jsonl),
including the unrelated and delayed controls, and replayed all original
ledgers. Each rule had 50 matching notices and 20 controls. Wait never
launched early work. The original trial exceeded its 6% timing limit in
every arm. No new timing or performance comparison is implied.

| Rule | Unfinished at visibility | Writer admitted, before BEGIN | In transaction | In compute | A later writer call remained |
|---|---:|---:|---:|---:|---:|
| Wait | 0 | 0 | 0 | 0 | 0 |
| Cancel | 32 | 30 | 2 | 0 | 30 |
| Eager | 31 | 28 | 3 | 0 | 23 |
| Slack | 29 | 28 | 1 | 0 | 20 |
| Guard | 30 | 29 | 1 | 0 | 25 |

All 122 intervals began inside an admitted service writer ticket.
The last column can overlap earlier columns. In 115, the caller had
been admitted but had yet to invoke `BEGIN IMMEDIATE`. This interval
can include thread wakeup, connection setup and enabling foreign keys.
The other seven were in the SQLite commit call. The traces cannot
isolate the cause. The publisher and service use the same FIFO gate.
The publisher can release its writer and admit a waiting service call
before it signals that the permission change is visible.

| Portion of remaining service | Total across 122 intervals, ns |
|---|---:|
| Writer admission wait | 0 |
| Admission through connection setup | 48,911,922 |
| BEGIN through acquisition | 21,208,119 |
| Transaction body | 380,807,911 |
| SQLite commit | 1,607,097,913 |
| Connection close | 35,111,059 |
| Gate release | 750,282 |
| Report computation | 399,465,421 |
| Other gaps | 3,558,751 |
| **Total** | **2,496,911,378** |

The [partition](scripts/pause_window.py) clips service intervals at both
ends and excludes competing publisher time. The independent [recount](evidence/pause/check.py)
agrees to the nanosecond. SQLite commits took 64.36% of the time after
visibility. Computation still took 399.47 ms in total because some
computations **started after** visibility. Zero mid-computation
interruptions in these traces says little about a different interpreter,
threading model or workload.

## Moving a tail without dropping a customer

Count a loss only when Wait met that same customer's deadline in the
matched queue, history and repeat. Start with an optimistic ceiling by
deleting the portion of the unfinished report after the first available
call boundary. Then put all that work back. Retain every customer who
was timely under the measured rule, including the one being paused.
Only the paused tail changes place. A fixed fee is charged at both
pause and resume.

| Rule | Measured losses vs Wait | Delete tail | Resume after first reply | Best slot, free | 0.1 ms each | 1 ms each | 5 ms each |
|---|---:|---:|---:|---:|---:|---:|---:|
| Wait | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Cancel | 6 | 3 | 1 | 2 | 2 | 2 | 2 |
| Eager | 3 | 3 | 0 | 3 | 3 | 3 | 2 |
| Slack | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| Guard | 10 | 4 | 0 | 3 | 3 | 3 | 2 |

The first-reply comparison has zero fees too. Allowing an impossible
instantaneous cut inside a writer did not increase the deletion ceiling.
Restricting Guard to cuts before writer calls retained three possible
recoveries for free, two at 1 ms each and one at 5 ms each.
The [full breakdown](evidence/pause/replay.json) also scores each named
call separately. The same restored ID can appear in several alternatives.
Do not add them.

**Case 008 illustrates the cost of putting work back.** D could pause
just before computation at 45.90 ms. Deleting 51.55 ms makes C and F
look recoverable. Deferring D through C's reply would push D to
355.28 ms, beyond its 316 ms deadline. Resuming after F instead leaves
D at 295.34 ms and brings F to 243.79 ms, within its 268 ms deadline.
C remains late.

**Case 307 had a different opportunity.** B had retired with a report
already in private escrow. Deferring the final release until after C
would advance F and C by 7.10 ms before fees. B would finish at
316.93 ms against a 348 ms deadline. F's margin is only 1.88 ms before
fees. It loses that gain in the 5 ms scenario.

The other six Guard losses remain in the record. Case 016 lost four
customers and spent 3.92 seconds in SQLite commits. Its remaining
early work was too short to cover any of the four misses. Case 261
lost A without unfinished early work. The delayed-notice control 283
lost D with no early launch.

### Why the search can use one pass

For a tail of length *L* moved past a later reply originally at *T*,
with *f* charged each way, intervening replies advance by *L − f*.
The paused reply becomes *T + 2f* and all later replies slip by *2f*.
The earliest permitted cut gives the largest advance. A later cut
cannot help the postponed customer under these assumptions.

Every originally timely later customer with less than *2f* slack must
precede resumption. If the paused customer was timely, its deadline less
*2f* caps the last possible position. The [linear scan](scripts/pause_window.py)
takes the earliest feasible position that restores the largest number
of Wait identities. An [independent enumeration](scripts/pause_oracle.py)
rebuilt the segment order for every eligible cut and insertion. All
5,368 comparisons agreed, including 2,308 with a nonempty cut list.
[Tests](tests/test_pause.py) also compare 3,000 seeded small schedules.

This upper bound applies to one moved tail, a fixed order otherwise,
identical durations and a fixed visibility time. A live broker cannot
know those durations in advance. See the [definitions and related work](research/pause-plan.md)
on limited preemption, query suspension and deadline commitments.
Novelty remains open.

## Functional evidence with real source bytes and logical ticks

After the initial analysis, a [separate functional check](research/pause-conformance.md)
selected every free event-boundary move with a positive protected gain.
There were seven, restoring eight lost identities in the model. No
move was selected from Wait or Slack. The [fixture](scripts/pause_conformance.py)
reconstructed the service order on a single thread. It kept the original
withdrawal position among the service writer calls, settling the notice
immediately after that withdrawal. It used the same six reports and
original 4–8 MiB detail sources with certified summaries. It did not
reproduce the timing of the two Linux threads.

| Logical run | Delivered | Withheld | Check |
|---|---:|---:|---|
| Original order | 42 | 0 | Matches the 42 archived outputs |
| Deferred tail | 42 | 0 | Same bytes, routes, epochs and destinations in the selected order |
| Withdraw customer's own grant during pause | 35 | 7 | Only the seven newly prohibited effects were absent |

The paused input stays in its exposed epoch. When pausing before compute,
the broker checks the handoff again before using the retained source.
After capture the immutable report remains private until the existing
release check succeeds. The negative controls stopped one report at
observation, two at renewed handoff and four at release. The [verifier](scripts/pause_verify.py)
checked the authority histories, stored effects and reply order for all
21 fresh SQLite files. It does not independently reconstruct every
nonmutating call. These selected cases establish functional compatibility
for the orders exercised. They do not establish timing, containment,
production safety or a comparison with Groundhog.

The [offline Linux run](evidence/pause/verified.json) used one CPU quota,
256 MiB and a 64-task cap. Peak usage was 143.75 MiB and six tasks,
including replay of the original archive. No memory events were recorded.
[All 443 Linux tests passed](evidence/pause/linux-tests.log).
[macOS ran 443 tests with 18 skipped](evidence/pause/host-tests.log).
The [environment record](evidence/pause/environment.json) includes two
reduced-fixture development errors and their corrections.

## What to test next

Try deferring a report already captured and retired, just before its
release transaction. The broker needs to keep only a private artifact
reference at that point. Require revalidation at release and a bounded
queue. Test whether an online rule can predict a useful resumption slot
without seeing the later replies. Compare to no deferral, release after
one reply, and simple deadline order. Record losses to the deferred
customer as well as gains to other customers. Keep strict waiting and
the strongest simple early-service rules in the comparison.

## Reproduction

The [interval plan](https://github.com/Abhishekpundir23/cohortguard-lab/commit/4724b984135f307b6265e317d9dd4f4033b3bcde)
preceded the [implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/d5bd34d2a40913a6f5a71df924ac4399acf527f9).
Use the results checkout with Python 3.12 and SQLite deserialize support.
The following verifies the saved [raw ledgers and logical calls](evidence/pause/functional.zip)
using the [original measurements](evidence/pending/raw.zip). See
[commands and limits](evidence/pause/environment.json) for fresh execution.

```sh
set -eu
out=$(mktemp -d)
base=evidence/pause
shasum -a 256 -c "$base/SHA256SUMS"
python3 -B "$base/check.py" > "$out/recount.json"
python3 -B -m scripts.pause_replay --recount "$out/recount.json" --rows "$out/rows.jsonl" > "$out/replay.json"
python3 -B -m zipfile -e "$base/functional.zip" "$out"
python3 -B -m scripts.pause_verify "$out/checks" > "$out/verified.json"
for item in rows.jsonl replay.json recount.json verified.json
do
    cmp "$out/$item" "$base/$item"
done
python3 -B -m unittest discover -s tests -p 'test_pause.py' -v
```

[Per-case rows](evidence/pause/rows.jsonl) use nanoseconds relative to
request start, customer indices 0–5 and bit masks with A in bit zero.
A null window means no launched report crossed visibility. A missing
move at a fee means that no protected gain was found. The [independent
recount](evidence/pause/recount.json) includes the controls and the full
stage partition. Only the archived service replies are observations.
All shifted finishes are projections.
