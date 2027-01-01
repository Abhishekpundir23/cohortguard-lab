# Can a pending withdrawal stop input handoff without discarding legitimate work?

**Yes, within this scripted window.** Waiting and immediate cancellation both prevented 36 handoffs that led to rejected private reports under a fresh database check alone. When a withdrawal was aborted, waiting also saved six clean restarts. But a simple rule that waits for a matching notice and then checks again predicted the same initial handoff decisions in all 72 Park cases. We have no evidence of a distinct new mechanism or a deadline advantage.

## What the broker can stop

The [previous experiment](READSET_RESULTS.md) recorded possible exposure in one transaction. If a withdrawal was waiting behind it, the broker could still compute a private report that the store would refuse. This experiment separates three times that are easy to conflate.

1. A trusted publisher admits a notice that a named grant may be withdrawn. Duplicate IDs are idempotent. An abort closes the notice without changing the grant.
2. The broker selects its first input reference. It checks the worker epoch, exact cumulative origins, grant status and expiry under the SQLite writer. It checks pending IDs and samples expiry again under a lock shared with notice admission. Only the selected representation leaves the broker.
3. The publisher's withdrawal transaction commits. Once committed, the withdrawal independently blocks a later transfer and any later store release. The publisher can also commit before a delayed notice arrives.

This order varies by case. A receipt in the notice register can suppress or delay a transfer. It can never grant access. A reference already returned cannot be withdrawn by this mechanism. All workers here are logical epochs inside one trusted process.

| Measured rule | Matching notice still pending after a successful grant check | If the notice is subsequently aborted |
|---|---|---|
| Recheck | Use the live database decision | Complete the original |
| Cancel | Discard this attempt and retire the epoch | Start again, recording all origins in a clean epoch |
| Park | Keep the original observation and withhold the input | Recheck all authority and expiry before handing over the input in the same epoch |

The [broker](cohortguard/handoff.py) retains a bounded set of 16 notice IDs per request, including settled IDs to recognize repeats. A fresh input check requires exactly the three observed grants and a known active epoch. Cancel and Park can both use a clean epoch for a still-legal alternative. The original exposure records remain in the ledger even if the worker received no input. The independent release check still binds the private report, destination, quota and every observed source.

[Park and Sandhu](https://profsandhu.com/journals/tissec/p128-park.pdf#page=19) discuss event-driven authorization checks. [Chubby section 2.7](https://atc.usenix.org/legacy/events/osdi06/tech/full_papers/burrows/burrows_html/index.html) describes pre-change invalidations and discusses holding access while invalidation is pending. The narrower question is whether keeping an unused observation adds anything beyond waiting on a matching notice and checking again.

## Trial design

The [frozen plan](research/handoff-plan.md) specifies [216 requests](evidence/handoff/cases.jsonl) on one development queue. Each of 12 histories runs six times per rule. Every ordering of the three arms appears once per history. The [Linux fixture](scripts/handoff_fixture.py) holds 36 MiB of synthetic sales detail and equivalent certified partition totals. It serves A first on summary VX, followed by the other five customers in deadline order. Each customer can retry once. When VX is lost, an authorized rebuild reads the actual DX bytes. Losing DATA blocks every route.

A separate publisher thread handles notices and withdrawals on deterministic barriers. The service and publisher use the same FIFO writer gate. An inside notice is admitted while A’s first observation is open. A gap notice is admitted between its fresh grant check and locked selection. An already committed withdrawal can be visible with or without a notice. In the started case the reference is already out when the notice arrives, before computation. The synthetic workload finishes all late reports. No optimizer chooses a route based on a future event.

[Trace replay](scripts/handoff_trace.py) compares every action, grant check interval, pending ID and publisher barrier against an independent expected sequence. [Ledger replay](scripts/handoff_ledger.py) checks all epochs, recorded origins, captures, report bytes and effects, including canceled work. [A separate recount](evidence/handoff/check.py) reads the database and caller replies from the [raw archive](evidence/handoff/raw.zip). A transfer is a trusted in-process reference selection, observed in the caller trace. SQLite alone cannot prove that selection.

## Results

Each arm received 432 report offers including repeated cases. Every arm stored all 372 authorized reports exactly once, totaling 27,282 bytes, and withheld the remaining 60. No forbidden effect appeared. [Full replay](evidence/handoff/replay.json) and [independent recount](evidence/handoff/recount.json) agree.

| Across 72 requests per arm | Recheck | Cancel | Park |
|---|---:|---:|---:|
| Handoffs while a matching notice was pending | 42 | 0 | 0 |
| Total input transfers | 414 | 378 | 378 |
| Private reports refused at release | 42 | 6 | 6 |
| Refused private payload bytes | 3,066 | 438 | 438 |
| Recorded three-source observations | 426 | 432 | 426 |
| Authorized reports released from a second epoch | 126 | 132 | 126 |
| On-time reports / 372 | 339 | 339 | 334 |

The 42 pending decisions per arm cover seven histories repeated six times. In 36 of them a relevant grant was actually withdrawn. Recheck computed 36 private reports the store later refused. Cancel and Park stopped those inputs. Across the six aborts, Recheck had already handed over the summary, Park resumed it in the same epoch, and Cancel had to start again. Cancel spent a total of 444 ms from start through retirement on those six discarded attempts, including the publisher barriers. That is not a measured time saving for Park.

The **six remaining refusals** per arm were the cases where input had already been handed out. Before transfer, an already committed withdrawal stopped all three arms even when the notice was late. Duplicate notice delivery left one pending ID. The unrelated VY notice never stopped A on VX. With shared DATA withdrawn no report could be released, and withdrawing both VX and DX left only the three Y customers authorized. The [per-case rows](evidence/handoff/rows.jsonl) record response times, epochs and a timely bit mask with A in bit zero.

### What the simple control explains

For A’s original epoch, wait if any current pending request covers A, DATA or VX. Then recheck current authority. If it fails, use the same clean recovery rule as the other arms. This [logical control](scripts/handoff_trace.py) agreed with Park’s initial and resumed transfer decisions in **72 of 72** cases. It has no separately measured timing. Park and Cancel sent equal numbers of inputs in every matched block and chose the same released epochs and routes in 66 of 72 blocks. The six differing blocks were all aborts. The more elaborate notice bookkeeping supports duplicates, but this trial shows no decision advantage over simple waiting.

## Deadlines and cost

| Measurement | Recheck | Cancel | Park |
|---|---:|---:|---:|
| Median service time, ms | 239.82 | 234.89 | 238.74 |
| Maximum service time, s | 5.413 | 5.221 | 5.145 |
| P90 variation within each history | 43.58% | 58.51% | 54.14% |
| Median notice to commit, ms | 4.46 | 4.29 | 4.37 |
| P90 notice to commit, ms | 9.00 | 9.14 | 9.47 |
| Total service wall time, s | 37.918 | 38.322 | 37.906 |
| Total process CPU, s | 2.739 | 2.637 | 2.651 |
| Setup outside service, s | 11.094 | 11.355 | 12.740 |
| Instrumented transactions including grants | 3,786 | 3,738 | 3,756 |

Deadlines range from 252 to 340 ms from just before starting A. A credit requires a successful store reply within that customer’s deadline. Service includes handling notices, waiting at barriers, all retries and all late work. Notice latency runs from the publisher’s first completed notice admission to the end of the corresponding SQLite commit. There were 60 such intervals per arm. A duplicated ID counts once. Aborts have no commit. Six late notices per arm arrived after the commit and are recorded separately as negative intervals. These waits reflect the imposed barriers.

**Park lost six timely customer identities and gained one against each measured baseline.** Five losses against each arose in the same customer-withdrawal block. In case 015, A was no longer authorized and B through F all missed their deadlines. SQLite commit calls took 1.115 s of the 1.149 s Park request. Both comparison requests in that block finished within 170 ms. Over all requests, 88.5–89.0% of service wall time fell inside SQLite commit calls. The [exploratory breakdown](evidence/handoff/diagnostic.json) shows the four blocks where timely identities differed. The source of the delays remains unresolved.

Variation is the nearest-rank p90 across each arm’s absolute fractional deviations from each history’s six-repeat median. Every arm exceeded the 6% threshold. All observations were retained. The deadline comparison failed the repeatability, positive gain and no-loss criteria. Keep all paths experimental.

## Scope and next experiment

The offline container had a one-CPU quota, 256 MiB of memory and a 64-task cap. The cgroup peaked at 76.35 MiB and five tasks with no memory-limit event. Constructing and certifying the shared pool took 0.251 s outside service. Each arm used 7,618,560 bytes of final ledgers on the output bind mount. The [Linux suite](evidence/handoff/linux-tests.log) passed all 415 tests. The [host run](evidence/handoff/host-tests.log) reported 415 tests with 18 skips and no failures.

This synthetic workload exercises real SQLite effects and separate application threads. The schedule settles each pending notice before any computation. It cannot establish behavior under a stalled publisher, independent live arrival times, process compromise, crash recovery or partial streaming. It does not demonstrate production containment or a general defense against AI-driven attacks. The earlier Groundhog integration remains unstable and was not rerun. The next experiment should vary ledger storage location while holding the broker, authority and durability settings fixed.

## Reproduction

The [environment record](evidence/handoff/environment.json) includes the [protocol commit](https://github.com/Abhishekpundir23/cohortguard-lab/commit/9cff162e047dbb65385bd384e48ec0f66b8a3cec), [implementation commit](https://github.com/Abhishekpundir23/cohortguard-lab/commit/e14cee83c6aea95c8b8075a785ce11610be479a8), image, limits, fresh-run commands and versions. From the repository root with Python 3.12, verify the archived evidence as follows. Fresh runs will have different times.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/handoff/SHA256SUMS
python3 -B -m scripts.handoff_inputs > "$tmp/cases.jsonl"
cmp "$tmp/cases.jsonl" evidence/handoff/cases.jsonl
python3 -B -m zipfile -e evidence/handoff/raw.zip "$tmp"
python3 -B -m scripts.handoff_replay "$tmp/run-001" --rows "$tmp/rows.jsonl" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/handoff/replay.json
cmp "$tmp/rows.jsonl" evidence/handoff/rows.jsonl
python3 -B evidence/handoff/check.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/handoff/recount.json
python3 -B - <<'PY'
import json
from pathlib import Path
base=Path("evidence/handoff")
full=json.loads((base/"replay.json").read_text())
other=json.loads((base/"recount.json").read_text())
if other!={k:full[k] for k in ("totals","variation_ppm")}:
    raise ValueError("recount mismatch")
print("Independent recount matched")
PY
python3 -B evidence/handoff/diagnose.py > "$tmp/diagnostic.json"
cmp "$tmp/diagnostic.json" evidence/handoff/diagnostic.json
python3 -B -m unittest discover -s tests -p 'test_handoff*.py'
```
