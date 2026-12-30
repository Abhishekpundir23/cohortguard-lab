# Should the report server prepare a spare?

**Prefer skipping unnecessary reads in this workload.** The new rule preserved every timely reactive delivery in four modeled histories when a spare could fit before release. It also gained 11,180 timely reports. Isolation delivered 18,667 more timely reports than the new rule overall. Charging preparation against deadlines erased the advantage over reactive repair. In Linux measurements, 31 of 39 spare builds exceeded their allotted windows. The [advance criteria](research/spare-plan.md) failed.

## What changed

The [writer study](WRITER_RESULTS.md) found that all 42 late FIFO repairs had too little time for a rebuild by the time the original was refused. We tested preparing one alternate in advance. The [planner](scripts/spare_policy.py) compares the identities of timely reports with and without each feasible spare. It rejects a candidate if any timely reactive report would be displaced in any primary history, then chooses the largest total gain. It can abstain. It receives no future grant events.

The [service](scripts/spare_fixture.py) gives the spare its own read history, worker epoch and immutable escrow entry. No original is relabeled. Both variants require the report's own target. Some reports also include a second source's aggregate in the actual output. The trusted service refuses a target-only recipe for these and checks mandatory origins before submission. The existing controller revalidates current authority at each effect. The planner cannot issue grants or approve a release.

[Secure multi-execution](https://lirias.kuleuven.be/retrieve/dae8f13d-7257-49ef-9e5d-1d91360d577b), [materialized view authorization](https://dl.ifip.org/db/conf/sec/sec2012/BahloulCH12.pdf), [aggregate provenance](https://arxiv.org/abs/1101.1110) and [proactive computation](https://erichorvitz.com/cc_aij_horvitz.pdf) all have prior art. The narrower experiment is whether checking the set of timely reports across possible withdrawals justifies one extra build. Novelty remains unproven.

## Development screen

Each arm saw 1,024 six-report bursts, two profiles and three windows (100, 160, 225 ms). Four equally weighted histories covered no withdrawal, X, Y and both. That gives 24,576 cases per rule and 135,168 authorized report instances. The 128 reserved bursts were untouched. All arms use the same grants, FIFO admission, capacity, publication barrier and recovery opportunities. All finish late work. The controller receives the changes before the first attempt. Outcomes below use simulated time.

**With slack**, every arm waits until the reference preparation time plus the extra window. **Charged** compares preparation actually used plus service to the common reference preparation time plus each relative deadline. This counts all serial work including unused originals, and excludes idle time. It also credits isolation for saved reads. See the [frozen costs and rules](research/spare-plan.md). The two columns apply different accounting to the same work.

| Rule | Timely with slack | Gains / losses vs reactive | Timely charged | Gains / losses vs reactive | Mean prep ms | Mean total work ms |
|---|---:|---:|---:|---:|---:|---:|
| Isolated inputs | 124,869 | 30,393 / 546 | 135,168 | 40,146 / 0 | 960.70 | 1,001.08 |
| Reactive | 95,022 | 0 / 0 | 95,022 | 0 / 0 | 1,155.70 | 1,421.20 |
| Alphabetic | 104,240 | 9,384 / 166 | 44,967 | 2,244 / 52,299 | 1,260.73 | 1,473.55 |
| Best fixed order | 104,374 | 9,463 / 111 | 44,639 | 2,298 / 52,681 | 1,261.89 | 1,474.12 |
| Earliest deadline | 104,326 | 9,558 / 254 | 43,007 | 794 / 52,809 | 1,261.08 | 1,473.72 |
| Longest scan | 104,691 | 9,867 / 198 | 39,262 | 1,241 / 57,001 | 1,278.89 | 1,482.62 |
| Earliest last feasible start | 104,804 | 10,003 / 221 | 40,608 | 849 / 55,263 | 1,271.99 | 1,479.17 |
| Paired comparison | 106,202 | 11,180 / 0 | 45,374 | 1,217 / 50,865 | 1,252.65 | 1,469.51 |

The [independent recount](evidence/spare/recount.json) scored all 720 fixed priority orders directly. FCADEB won on pooled primary slack credits in hindsight. We used that order unchanged for stress and charged accounting. Last feasible start changed 797 of 6,144 choices versus earliest deadline and 557 versus longest scan. Paired comparison differed from last start 2,016 times and abstained on 215 of 5,347 opportunities. Its zero primary losses follow from an explicit filter using the same model and histories as the screen.

- **Unchanged permissions.** All arms delivered 34,476 on time with slack. The paired rule spent an extra 96.95 ms per burst on average over reactive repair and delivered only 15,769 on time when charged.
- **Genuinely required inputs.** In this profile the first report using each auxiliary must include its aggregate. With slack, isolation delivered 57,096 of 61,440 authorized instances on time, paired 52,586 and reactive 48,078. Isolation still benefits from omitting the other two incidental reads.
- **Additional target withdrawals.** Over 73,728 stress cases per arm, paired delivered 259,059 of 337,920 authorized instances on time with slack, reactive 234,387 and isolation 298,767. Paired lost 266 timely reactive reports outside the four histories it protected. There is no general preservation guarantee.

### Why isolation can still miss an individual report

With slack, 687 primary report instances were timely only under paired comparison and 19,354 only under isolation when comparing those two arms. In incidental burst 1 with a 225 ms window and both auxiliaries withdrawn, C and E share a 32.867 ms deadline. Isolation commits C first, then E at 34.340 ms. Paired sees a quick refusal for C, commits E's spare at 28.151 ms, then rebuilds C late. The earlier refusal saved a store slot. It did not make a spare intrinsically faster than a clean original.

## Bounded Linux diagnostic

The [56 frozen cases](evidence/spare/cases.jsonl) exercised seven arms in eight blocks. The retrospective best fixed order was screen-only. One Linux process used one CPU quota, a 256 MiB limit, a 64-task limit, no network and eight retained 4 MiB synthetic sources per case. Each case had its own SQLite ledger. The broker was serial with one caller and no concurrent publication. The window was observed, never enforced by cutting off computation.

- [Replay](evidence/spare/replay.json) reconciled **301 authorized effects from 336 offers**, with zero forbidden, missing or duplicate effects. Of 84 refusals, 49 led to successful repairs and 35 were terminal. The latter included 21 lost mandatory auxiliary permissions and eight prepared spares whose own target was withdrawn. The caller trace records refusals. SQLite records successful mutations.
- There were 424 captures, including 39 spares and 49 retries. The retained ledgers used 5,963,776 bytes. Batch memory peaked at 53.53 MiB with zero memory limit events. Process CPU totaled 97.07 seconds over 115.64 seconds of summed case wall time.
- Spare builds consumed 8.69 seconds. All original builds consumed 90.19 seconds and retries 9.37 seconds. Across all attempts, inspection used 0.314 seconds and store calls 3.118 seconds. The model uses earlier pilot prices, approximates each auxiliary scan at 65 ms and omits separate planning and inspection charges. Real timings include both.

| Target passes | Spares | Modeled build ms | Observed median ms | Over window | Read and scan alone over window |
|---:|---:|---:|---:|---:|---:|
| 1 | 13 | 85.03 | 126.20 | 7 | 2 |
| 2 | 11 | 149.41 | 216.55 | 9 | 7 |
| 3 | 15 | 214.80 | 302.99 | 15 | 15 |

The [post hoc timing breakdown](evidence/spare/diagnostic.json) separates observed read plus aggregate time from worker startup, capture and retirement. All 31 overruns persisted after excluding planning. The read and scan alone exceeded the window in 24. These observations do not establish why the earlier pilot differed. They rule out trusting its estimates for admission here.

The Linux batch checks honest computation and store behavior. It establishes neither containment nor a performance ranking. The prior 6% repeatability threshold still applies. No Groundhog runs were repeated or modeled. Its [integration failures](research/groundhog-reproduction.md) still prevent a speed comparison.

## Reproduction

[Revisions and commands](evidence/spare/environment.json) pin the image and source. The [logical rows](evidence/spare/screen.jsonl.gz) store each profile once per burst. Variant −2 means isolated, −1 reactive and 0–5 the spare index. Each history stores two timely bit masks (slack, charged), preparation ns, service ns and the authorized mask. Bit zero represents A. The [screen](evidence/spare/screen.json) checks 163,840 distinct variant histories against a second implementation. The [raw archive](evidence/spare/raw.zip) includes caller timings, ledgers, counters and the batch log. All [358 Linux tests](evidence/spare/linux-tests.log) passed. The [host suite](evidence/spare/host-tests.log) passed 340 and skipped 18 Linux-only tests.

Run from the repository root with Python 3.12.

```sh
set -eu
tmp=$(mktemp -d)
shasum -a 256 -c evidence/spare/SHA256SUMS
python3 -B -m scripts.spare_inputs > "$tmp/cases.jsonl"
cmp "$tmp/cases.jsonl" evidence/spare/cases.jsonl
python3 -B -m scripts.spare_screen evidence/spare/screen.jsonl.gz > "$tmp/screen.json"
cmp "$tmp/screen.json" evidence/spare/screen.json
python3 -B -m scripts.spare_screen --generate "$tmp/new.jsonl.gz" > "$tmp/new.json"
cmp "$tmp/new.json" evidence/spare/screen.json
gzip -dc "$tmp/new.jsonl.gz" > "$tmp/new.jsonl"
gzip -dc evidence/spare/screen.jsonl.gz | cmp - "$tmp/new.jsonl"
python3 -B evidence/spare/check.py > "$tmp/recount.json"
cmp "$tmp/recount.json" evidence/spare/recount.json
python3 -B -m zipfile -e evidence/spare/raw.zip "$tmp"
python3 -B -m scripts.spare_replay "$tmp/run-001" > "$tmp/replay.json"
cmp "$tmp/replay.json" evidence/spare/replay.json
python3 -B evidence/spare/diagnose.py > "$tmp/diagnostic.json"
cmp "$tmp/diagnostic.json" evidence/spare/diagnostic.json
python3 -B -m unittest discover -s tests -p 'test_spare*.py'
```
