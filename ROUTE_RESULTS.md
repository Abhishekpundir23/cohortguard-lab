# When a source closes, can another authorized source finish the report?

**The server recovered authorized reports, but we found no reliable speed advantage.** All 816 reports with a valid route reached the store in 168 Linux cases. The other 192 stayed blocked. A full search gained 33 timely reports over reactive recovery in the primary model. A seven-choice search recovered 31 of those gains in a later comparison. Charging the full search its measured median planning time reversed its modeled advantage. Timing variation exceeded the frozen limit.

## The access decision

Each customer report contains the count and sum of sales in one snapshot. The server can scan detailed rows (D) or combine exact preaggregated partitions (V). Both supply the entire answer. Every release needs the customer grant, the shared DATA grant and permission for the actual source in group X or Y. This assumes policy allows the two representations separately. A withdrawal of permission for the data itself must go to DATA.

For example, if VX closes, an X report may be recomputed from DX while both common grants and DX remain live. The server creates a fresh worker epoch and captures a distinct artifact with its own reads. If DATA closes, the original, the replacement and any spare all lose release authority. Matching bytes confer no rights.

The [snapshot checker](cohortguard/route_data.py) rejects stale, missing, overlapping and inconsistent partitions, including compensating errors that preserve the grand total. It checks every 64 KiB range and the detailed rows against the synthetic fixture. Both recipes also matched an [independent arithmetic answer](evidence/routes/preflight.txt) for all 18 customer and size combinations. This validation depends on trusted ingestion of immutable snapshots. The [broker](scripts/route_fixture.py) records the actual inputs and checks mandatory origins. The existing SQLite controller revalidates grants inside each store transaction. The planner can only propose routes and service order.

[Equivalent aggregate rewrites](https://arxiv.org/abs/cs/0011024), [aggregate provenance](https://arxiv.org/abs/1101.1110), [view authorization](https://dl.ifip.org/db/conf/sec/sec2012/BahloulCH12.pdf) and [access to alternative derivations](https://drops.dagstuhl.de/storage/00lipics/lipics-vol048-icdt2016/LIPIcs.ICDT.2016.10/LIPIcs.ICDT.2016.10.pdf#page=13) have precedents. The question tested here is whether choosing the initial route to preserve *which customers* meet deadlines improves on cheaper rules. Novelty remains open.

## Model with all builds charged

The [frozen plan](research/route-plan.md) uses 128 development queues of six reports. The 128 reserved queues remain untouched. Every policy has the same source grants, one optional spare, immutable escrow, FIFO lane, publication history and recovery opportunities. Five primary histories cover unchanged grants and each single source withdrawal. Five stress histories include paired withdrawals and the common data block. Permission changes occur after initial capture and before all store attempts. Late work always finishes.

The [planner](scripts/route_policy.py) searches 64 route assignments with seven spare choices each. Count maximizes the total number of timely deliveries. Preserve requires every report that reactive delivers on time to remain timely in that particular primary history. Both use the same cost and tie rules. Except for the first row, all arms use Moore–Hodgson scheduling to prioritize jobs estimated to fit, then complete deferred work and terminal refusals.

| Preparation and dispatch | Primary timely / 3,840 | Gained / lost vs reactive | Stress timely / 1,792 | Gained / lost vs reactive |
|---|---:|---:|---:|---:|
| All summaries, earliest deadline | 2,824 | 52 / 697 | 717 | 19 / 476 |
| All summaries, reactive | 3,469 | 0 / 0 | 1,174 | 0 / 0 |
| Alternate detail and summary | 2,338 | 72 / 1,203 | 893 | 138 / 419 |
| Earliest deadline spare | 2,579 | 15 / 905 | 837 | 38 / 375 |
| Count | 3,503 | 35 / 1 | 1,187 | 27 / 14 |
| Preserve | 3,502 | 33 / 0 | 1,187 | 27 / 14 |

[Independent replay](scripts/route_oracle.py) reproduced the [plans and service histories](evidence/routes/screen.jsonl). The primary no-loss property follows from the filter under the very same costs and histories. Stress lost 14 timely IDs. Neither search ever chose a spare. Preserve changed the initial route on 33 of 128 queues. The [two searches differed](evidence/routes/screen.json) on **only queue 57**. When VX closed, Count delivered customer D on time but displaced customer C. When VY closed it gained customer F. Preserve retained the all-summary plan to protect C.

### What the extra computation buys

Two [post hoc checks](evidence/routes/sensitivity.json) limit the result.

- Restricting Preserve to all summaries or one detail substitution evaluates seven plans. This matched 126 of 128 full choices, differing only on queues 55 and 61. It delivered 3,500 timely primary reports, two fewer than the 448-plan search.
- The frozen model charges all copies and repairs but assumes zero selection time. Adding 6.558 ms to Preserve alone, its observed median selection time rounded here, and recomputing dispatch with the same plans produced 3,433 timely primary reports. It gained 38 IDs and lost 74 against the unchanged reactive model. This is an isolated sensitivity check. It uses neither measured execution costs for the remaining operations nor a refitted policy.

## Measured Linux service

One offline Linux container had a one-CPU quota, 256 MiB memory and 64 tasks. The two immutable source pools retained 70 MiB of detailed rows plus partitions. The peak was 88.52 MiB with no memory-limit events. Each case used a fresh ledger. A single caller serialized ingestion of grant changes and report attempts. No change raced a store call.

The [ledger audit](scripts/route_ledger.py) checked each epoch, exact reads, independently reconstructed payload, withdrawal, quota and effect. The [timing replay](scripts/route_replay.py) checked ticket order, transaction intervals, dispatch and response deadlines. A [separate recount](evidence/routes/recount.json) read the archived replies and stored effects without the planner. Both agreed.

| Outcome | Reports |
|---|---:|
| Offered | 1,008 |
| Delivered from original | 650 |
| Delivered from spare | 5 |
| Delivered after a fresh authorized retry | 161 |
| Blocked by DATA, alone or with VX | 144 |
| Blocked by losing both X sources | 36 |
| Blocked by loss of customer A with VX | 12 |
| Forbidden, missing legitimate or duplicate effects | 0 |

There were 353 refused attempts including the 161 subsequently repaired. Denials are in the caller trace. SQLite records successful mutations. Closing both summary sources still allowed all 72 reports in those blocks. Closing DATA blocked every offer in both DATA histories.

### Actual response deadlines

Time starts before selection and includes preparation, changes, scheduling, reads, capture, validation, refusals, recovery and store responses. Preparing and certifying the two shared snapshots took 0.394 s including input creation. Grant setup across 168 cases took 8.919 s. Both were recorded separately before request arrival. Total request wall time was 45.398 s with 6.152 s process CPU. The [full measurements](evidence/routes/replay.json) include every response, build duration and disposition.

| Arm | Unchanged / 60 | Single source / 48 | Stress / 28 |
|---|---:|---:|---:|
| Earliest deadline | 60 | 37 | 14 |
| Reactive | 60 | 40 | 16 |
| Split | 51 | 40 | 19 |
| Spare | 48 | 37 | 15 |
| Count | 60 | 42 | 16 |
| Preserve | 60 | 42 | 16 |

**No ranking follows from this table.** Both searches picked the same all-summary preparation as reactive on both frozen Linux queues. These measurements cannot attribute a difference to the alternative choice. Preserve gained three IDs but lost one on single withdrawals. The pooled p90 deviation from unchanged median durations was **7.415%**, above 6%. Seven of 60 unchanged samples exceeded 6%. The largest stage deviations in those samples were in reads, capture and retirement, or store attempts. Changed cases had only one repeat.

The [timing breakdown](evidence/routes/diagnostic.json) also shows that detail builds at 4, 6 and 8 MiB took medians of 36.58, 39.88 and 43.53 ms against estimates of 46, 54 and 62 ms. Summary builds clustered around 29.3 ms. The model overprices the detail route here. These are synthetic in-process measurements on one machine. They establish neither containment nor readiness to defend production servers. The [Groundhog integration](PRESERVATION_RESULTS.md) remains unstable and was neither repeated nor replaced by a model.

## Reproduce

See the [commands and source revisions](evidence/routes/environment.json), [case order](evidence/routes/cases.jsonl) and [raw ledgers, traces, resource counters and log](evidence/routes/raw.zip). The [Linux suite](evidence/routes/linux-tests.log) passed all 379 tests. The [host suite](evidence/routes/host-tests.log) passed 361 and skipped 18 Linux-only tests. Each logical output tuple contains service order, timely mask, authorized mask, initial preparation ns and last response ns. Bit zero represents A.

From the repository root with Python 3.12, regenerate the deterministic results and independently rescore the archived measurements.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/routes/SHA256SUMS
python3 -B -m scripts.route_inputs > "$tmp/cases.jsonl"
cmp "$tmp/cases.jsonl" evidence/routes/cases.jsonl
python3 -B - <<'PY' > "$tmp/preflight.txt"
from scripts.route_fixture import intake
from scripts.route_ledger import _payload
import json
for size in (4,6,8):
    pool, costs = intake({"jobs":[["X",size,1]]*6})
    for i, row in enumerate(costs):
        answer=json.loads(_payload(i,size))
        expected=(answer["count"],answer["total"])
        if row["answers"] != [expected,expected]:
            raise ValueError("aggregate mismatch")
        print(size,row["target"],row["partitions"],*expected)
    del pool
PY
cmp "$tmp/preflight.txt" evidence/routes/preflight.txt
python3 -B -m scripts.route_screen --generate "$tmp/screen.jsonl" > "$tmp/screen.json"
cmp "$tmp/screen.json" evidence/routes/screen.json
cmp "$tmp/screen.jsonl" evidence/routes/screen.jsonl
python3 -B -m zipfile -e evidence/routes/raw.zip "$tmp"
python3 -B -m scripts.route_replay "$tmp/run-001" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/routes/replay.json
python3 -B evidence/routes/check.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/routes/recount.json
python3 -B - <<'PY'
import json
from pathlib import Path
base=Path("evidence/routes")
full=json.loads((base/"replay.json").read_text())
other=json.loads((base/"recount.json").read_text())
if other!={k:full[k] for k in ("totals","p90_ppm")}:
    raise ValueError("recount mismatch")
print("Independent recount matched")
PY
python3 -B evidence/routes/diagnose.py > "$tmp/diagnostic.json"
cmp "$tmp/diagnostic.json" evidence/routes/diagnostic.json
python3 -B -m scripts.route_sensitivity > "$tmp/sensitivity.json"
cmp "$tmp/sensitivity.json" evidence/routes/sensitivity.json
python3 -B -m unittest discover -s tests -p 'test_route*.py'
```
