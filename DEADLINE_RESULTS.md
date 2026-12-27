# Which reports still count when permission changes?

27 December 2026. A revoked source blocked two captured copies of reports that needed only B1. The driver left one pending and regenerated the other from B1 in a fresh worker. The first missed its deadline. The second received a successful acknowledgment at the deadline. A third B1 report had been captured before the worker saw the revoked source. Its original copy remained eligible and also finished on time.

Both Linux process engines produced the same classifications. The workload, deadlines and losses were scripted to exercise the accounting rules. **Three of twelve offers had a verified on-time result.** This fraction describes the chosen cases. It does not estimate service reliability.

## Observations per engine

The [fixed schedule](cohortguard/deadline_demo.py) contains 69 steps and 12 offered recipes, including one explicit rejection. Eleven were admitted. Fifteen release attempts produced seven new SQLite effects, five refusals and three exact retries. The independent temporal audit replayed 61 authority events and verified seven release charges. One stored effect became disputed when a tracking fault was injected.

| Report | Required grant | Deadline | What the broker observed | Outcome |
|---|---|---:|---|---|
| preserved | B1 | 10 | Captured before A1 exposure. Effect 27 acknowledged at 10 | Confirmed on time |
| before | A1 | 10 | Required grant revoked at 9, attempt denied | Canceled |
| collateral | B1 | 10 | A1 was also present at capture. No repair after refusal | Miss |
| repaired | B1 | 10 | Same refusal, clean regeneration, effect 33 acknowledged at 10 | Confirmed on time |
| rejected | B1 | 10 | Scripted capacity rejection at arrival. B1 remained valid | Miss |
| tie | A2 | 10 | Required grant revoked at 10 before the attempt | Canceled |
| after | A3 | 10 | Still pending at 10, revoked at 11 | Miss |
| late | H1 | 16 | Effect 39 at tick 13, grant revoked at 14, reply at 17 | Late, counted as a miss |
| lost | D1 | 16 | Effect 44 at tick 13, original reply lost, retry at 14 after revocation | Timing unknown |
| disputed | J1 | 16 | Effect 51 acknowledged at 14, tracking fault at event 52 | Timely reply, origins disputed |
| overdue | F1 | 15 | First call at 16 created effect 59, reply lost, retry at 19 | Definite miss despite missing reply |
| exact | F1 | 16 | Effect 60 acknowledged at 16, retry at 19 after revocation | Confirmed on time |

**Five known misses**, two cancellations, one unresolved timing case, one disputed timely effect and three confirmed timely effects account for all twelve offers. Counting only admitted work gives 3/11. For B1 alone, that choice changes the reported fraction from 2/4 to 2/3 by dropping the rejected task. The [raw results](evidence/deadline/results.json) retain both denominators, each grant's outcomes and the separate timing and provenance fields.

## How to read the evidence

- The immutable recipe specifies one required grant generation and an input version. Every captured copy separately carries the worker's accumulated exposure. A revoked collateral source blocks that copy while the original recipe may remain eligible for clean repair. The evaluator never grants release.
- Logical policy events precede new attempts at the same tick. The deadline closes after those events and any replies at that tick. A required revocation through the deadline cancels a pending report. An earlier stored effect survives. A later revocation cannot erase a miss.
- The controller executes real local transactions. A scripted response queue delays or drops selected results before the logical broker sees them. Only the original successful reply can establish timely completion. A retry returns the original sequence. It supplies no missing acknowledgment time. If the first successful call itself began after the deadline, delivery by the deadline was impossible even with no response record.
- Tick values set the test clock. The ledger sequence establishes mutation order. Measured monotonic nanoseconds bracket each real driver step from setup and are excluded from deadline scoring. Neither the in-transaction check nor the simulated delivery tick identifies the physical storage commit instant.
- The [evaluator](cohortguard/deadline.py) reads the temporal audit and report bytes in one SQLite snapshot. It checks the fixed catalog, grant terms, sequence boundaries, synthetic aggregates, captured exposure, attempt bindings, retry replies and all actual effects. The trace is a trusted test observation saved at the end of the run. It cannot recover timing across a real broker crash.

The [boundary test](tests/test_deadline_matrix.py) matched a forward simulation on 380 valid five-tick histories with optional revocation, release and acknowledgment. The [integration tests](tests/test_deadline_demo.py) also reject inconsistent stores and altered observations, including omitted offers, moved revocations and relabeled retries. [All 150 Linux tests passed](evidence/deadline/linux-tests.log).

## Reproduction

The measured [source revision](https://github.com/Abhishekpundir23/cohortguard-lab/commit/f3e4b4b969d2ff9e21c6efdb41ddf833764f6f00) used Linux arm64, Python 3.12.15 and SQLite 3.46.1. The [environment record](evidence/deadline/environment.json) gives file hashes, the pinned image, command template and limits. Use Python 3.12 with SQLite JSON functions and a fresh output directory on Linux.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B -m cohortguard.deadline_demo --output work/deadlines
python3 -B -m cohortguard.deadline_demo --verify work/deadlines/exec
python3 -B -m cohortguard.deadline_demo --verify work/deadlines/fork
```

To reproduce the scores from the [published traces and ledgers](evidence/deadline/traces.zip) without starting workers, run the following in the checkout containing the evidence. If the source has changed, pass `--repo PATH_TO_MEASURED_CHECKOUT` to the replay script.

```sh
python3 -B evidence/deadline/replay.py
```

The script checks the archived file, result, source and test hashes and compares both recalculations with the saved results. Replay succeeded for both engines. A successful replay includes the expected disputed effect.

## Limits and next question

Each honest worker retained 4 MiB per synthetic input, reaching 8 MiB in the mixed epoch and 4 MiB after clean repair. An early development fixture had two pairs of identical input patterns. The recorded run uses distinct patterns for all eight generations, checked by a regression test. The whole container had one CPU quota, 256 MiB of memory and a 64-process limit. Payload counts exclude interpreter and controller overhead. The limits alone establish no memory pressure.

The [prior-art review](research/deadline-prior-art.md) describes existing work on retry records, permission ordering and timely completions. This experiment adds an accounting test. It establishes no novel mechanism, containment result, real-time performance advantage or comparison with Groundhog. The next question is whether a scheduling policy can preserve more timely authorized reports than reactive repair, source affinity and deadline ordering with the same real arrival times and total resources.
