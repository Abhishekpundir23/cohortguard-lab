# Can the broker serve other customers while permission changes are pending?

**The broker finished 100 independent reports while a matching notice was pending.
Guard failed to preserve every deadline.** In 70 Linux requests per rule it
delivered 377 reports on time against 315 for strict waiting. It gained
72 timely customer replies and lost 10. All five rules delivered exactly
410 authorized reports and withheld the other 10. Timing variation exceeded
the 6% limit in every arm. Keep this scheduler experimental.

## A scheduling rule for an unresolved permission change

A publisher announces a possible withdrawal after A's worker has recorded
its three source grants. A matching announcement stops the broker from
handing over report input. The pending epoch retains its prior exposure.
A second lane can publish a withdrawal or abort while the broker serves
other customers one at a time. The broker never sleeps with the SQLite
writer open. [Handoff checks](cohortguard/handoff.py), immutable capture
and current authority at release stay independent of the scheduler.

The [plan](research/pending-plan.md) distinguishes five rules. Wait holds
A's epoch and idles. Cancel retires it and starts eligible work in deadline
order. Eager uses that order but keeps A's epoch. Slack limits that order
to a prefix that leaves time for A's remaining authorized work. Guard
considers all eligible orders, protecting the customers who would receive
timely reports under Wait for **either outcome and every resolution time**
in a fixed-price model. It prefers more early jobs, then more work, then
earlier deadlines. The broker checks for visible resolution at each launch.
Once launched, a report runs through its store reply.

The [search](scripts/pending_policy.py) can keep a single safe order for
each completed subset. All orders reaching it have the same fixed cost
and remaining queue. For a job launched at time *t* and ending at *u*,
any resolution in (*t*, *u*] produces the same completion times for that
candidate. As resolution gets later, Wait can only lose timely identities.
So the hardest comparison in that interval is at *t* plus one nanosecond.
A tie at *t* stops the launch. Already completed jobs finish earlier than
under Wait. After the last early job, the suffix only skips work. This
argument depends on fixed nonnegative costs, identical resolution times
and one pending decision. The [independent oracle](scripts/pending_oracle.py)
enumerated ordered subsets and timeline breakpoints. It agreed on all
256 queue and notice combinations.

### Fixed-price model

Each of 128 development queues had two possible notices, two outcomes and
111 settlement times from 0 to 220 ms. These 56,832 scenarios per rule
reuse inputs. The [screen](evidence/pending/screen.json) and
[per-customer masks](evidence/pending/model.jsonl) are deterministic.

| Rule | Timely of 326,784 authorized | Gained vs Wait | Lost vs Wait |
|---|---:|---:|---:|
| Wait | 237,740 | 0 | 0 |
| Cancel | 314,983 | 78,337 | 1,094 |
| Eager | 315,382 | 78,108 | 466 |
| Slack | 315,382 | 78,108 | 466 |
| Guard | 313,997 | 76,257 | 0 |

For example, in queue 3, withdrawal of VX at 80 ms leaves A, C, D and F
timely under Wait. Eager starts F, B and E before A resumes. It loses C
while gaining B and E. Guard starts B and E and keeps all six timely.

Guard chose a different plan from Eager in 27 of 256 decisions. All were
shared V notices. Slack could never bind in this design. There are three
customers per group. The maximum cost for an A notice through resumption
is 11 + 2 × 27 + 3 × 43 + 17 = 211 ms. For V withdrawal it is
11 + 3 × 43 + 5 + 43 = 188 ms. The minimum deadline is 212 ms.
Any measured Eager versus Slack difference includes timing and planning
overhead even with identical intended orders.

### A simpler search did better in the model

After the primary comparison, [a greedy pass](evidence/pending/greedy.py)
tried eligible jobs once in deadline order. It skipped any job that failed
the same two-outcome preservation check. This isolates the value of searching
subsets from the value of the check itself. It differed on 13 of 256 plans,
preserved all timely Wait identities, and delivered **314,494** on time.
It gained 1,134 and lost 637 against Guard, a net gain of 497.
[These exploratory results](evidence/pending/greedy.json) weaken the case
for maximizing the number and duration of early jobs. Greedy had no Linux
arm in this experiment.

## Linux trial

The [fixture](scripts/pending_fixture.py) retained 74 MiB of detail across
two queues, plus certified summaries. Source generation, certification and
cross-checking both representations took 514.72 ms before service. The
service clock includes opening A, publication delays, scheduling, retries,
computation and replies. It excludes initial grant registration and trace
export. The two threads share one process and one FIFO SQLite writer.
The offline container had one CPU quota, 256 MiB and 64 tasks. Peak usage
was 95.10 MiB and six tasks, with no recorded memory events. This was a
real process measurement of synthetic customer reports on Docker Desktop
with bind-mounted ledgers. It does not test containment or hostile traffic.

The [350 schedules](evidence/pending/cases.jsonl) balance rule position
over five repeats per queue and history. Each report deadline runs from
the request start. Score the time the store replies to the broker. Match
customer identities within the same queue, history and repeat.

| Rule | Timely of 410 | Gained vs Wait | Lost vs Wait | Replies during matching notice | P90 variation |
|---|---:|---:|---:|---:|---:|
| Wait | 315 | 0 | 0 | 0 | 10.53% |
| Cancel | 387 | 78 | 6 | 108 | 16.38% |
| Eager | 391 | 79 | 3 | 112 | 11.73% |
| Slack | 394 | 80 | 1 | 111 | 13.56% |
| Guard | 377 | 72 | 10 | 100 | 17.94% |

The matching-notice column counts replies by visibility in the 50 requests
per arm with A parked or canceled. The raw early counts also include the
unrelated control, adding nine for Wait, nine for Cancel, and ten each
for Eager, Slack and Guard. Visibility is when the publisher signals
completion, after any durable withdrawal. It is distinct from authorization.
The replay checks disjointness of earlier releases against the actual
withdrawal in writer order. Every authorized effect was present with the
expected payload. No forbidden effect or disputed ledger was observed.

Variation is the nearest-rank p90 of 70 absolute relative deviations from
the corresponding five-repeat queue and history median. No rows were
removed. Against Eager, Guard gained one timely customer and lost 15.
Among the 20 pairs with different plans it gained one and lost 13.
Against Slack it gained two and lost 19. Against Cancel it gained eight
and lost 18. These differences do not establish a performance ranking.

### Where the ten losses occurred

The [timing breakdown](evidence/pending/diagnostic.json) retains each lost
identity and its paired waiting case. Blocking here measures the remaining
time to finish a launched report after publication becomes visible.

| Guard / Wait | Lost | Observation |
|---|---|---|
| 008 / 009 | C, F | The launched report still needed 51.91 ms when the withdrawal became visible. Wait had under 45 ms left for each customer. |
| 016 / 017 | A, C, E, F | SQLite commit calls took 3,921.53 ms of 4,197.38 ms in Guard and 165.89 ms in Wait. The cause of the stall is unresolved. |
| 261 / 262 | A | No early job was still blocking. Guard missed by 2.08 ms. Wait had 3.93 ms left. |
| 283 / 284 | D | Neither rule launched any early job in this delayed-notice control. Guard missed by 17.82 ms. |
| 307 / 308 | C, F | Visibility came 9.14 ms later relative to first refusal. Outstanding work then needed 14.37 ms. C missed by 0.93 ms and F by 5.22 ms. |

The fixed-price argument assumes identical settlement and service times.
The publisher competed for the writer and CPU. For the 50 matching
notices per rule, Guard's p90 delay past the publication target was
19.70 ms versus 9.37 ms under Wait. Its p90 time from dispatch to reply
for 8 MiB detail was 61.54 ms versus 43 ms budgeted. Its p90 plan time was
0.061 ms. These observations locate timing differences. They do not
establish a single cause or justify discarding the slowest case.

### What to test next

Compare the greedy rule with a version that can pause detail computation
between bounded chunks when resolution becomes visible. Keep the same
partial computation in its original exposed epoch, hold no writer during
computation, and recheck authority before resumption and release. Separate
interruptible computation from writer delays. First measure how much of
the observed blocking can actually be interrupted. Retain the existing
controls, every loss, and the 6% repeatability requirement. Backfilling
and deliberate idling have clear [prior art](research/pending-plan.md).
The preservation check is a research hypothesis. Novelty remains open.

## Reproduce and inspect

The [preregistration](https://github.com/Abhishekpundir23/cohortguard-lab/commit/4ba968d8b31f7b154f334693a8ecf6113ac2c6b9)
preceded the [measured implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/25daf0c8d801ead6a95f24ff2a52fd1db10463c1).
See [versions, resource limits and commands](evidence/pending/environment.json)
for a fresh run, including construction of the [raw archive](evidence/pending/raw.zip).
The pinned container ran offline. The complete test suites ran separately
after the measurements. [Linux](evidence/pending/linux-tests.log) passed
433 tests. [macOS](evidence/pending/host-tests.log) ran 433 with 18 skipped.
The reserved queues and the earlier Groundhog diagnostics were untouched.

Run from the results checkout with Python 3.12. The following uses fresh
temporary files and verifies the published measurements without re-timing.

```sh
set -eu
out=$(mktemp -d)
base=evidence/pending
shasum -a 256 -c "$base/SHA256SUMS"
python3 -B -m scripts.pending_inputs > "$out/cases.jsonl"
python3 -B -m zipfile -e "$base/raw.zip" "$out"
python3 -B -m scripts.pending_replay "$out/run-001" --rows "$out/rows.jsonl" > "$out/replay.json"
python3 -B "$base/check.py" > "$out/recount.json"
python3 -B -m scripts.pending_screen --rows "$out/model.jsonl" > "$out/screen.json"
python3 -B "$base/diagnose.py" > "$out/diagnostic.json"
python3 -B -m evidence.pending.greedy > "$out/greedy.json"
for item in cases.jsonl rows.jsonl replay.json recount.json model.jsonl screen.json diagnostic.json greedy.json
do
    cmp "$out/$item" "$base/$item"
done
python3 -B -m unittest discover -s tests -p 'test_pending*.py' -v
```

In [rows](evidence/pending/rows.jsonl), customer sets are bit masks
with A in bit zero through F in bit five. Lists of customers use
zero-based indices. A null finish means no release. Modeled masks use
the same bits, with entries at 0, 2, …, 220 ms from the first refusal.
The [transaction replay](scripts/pending_trace.py) binds the two lanes by
FIFO ticket, checks notices, handoffs and epochs, then [reconciles the
ledger and independently derived report bytes](scripts/pending_ledger.py).
The [second counter](evidence/pending/check.py) uses only standard-library
code, saved traces and SQLite rows. Its [totals and timing variation](evidence/pending/recount.json)
matched [replay](evidence/pending/replay.json).
