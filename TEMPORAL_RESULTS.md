# Was the report authorized when the store accepted it?

The [follow-up deadline experiment](DEADLINE_RESULTS.md) checks when a stored report can also count as a timely completion.

27 December 2026. Both Linux workers produced the same 42-event history. A report released at event 8 was valid even though its grant was revoked at event 11. A separate report released at event 32 became questionable when the monitor discovered a tracking fault at event 37. Looking only at the final revoked flags points to the wrong report in this example.

The [implementation](https://github.com/Abhishekpundir23/cohortguard-lab/commit/ab92922978e50595237e4be0bfff38494d6cc3c0) passed [all 140 Linux tests](evidence/temporal/linux-tests.log) and [GitHub CI](https://github.com/Abhishekpundir23/cohortguard-lab/actions/runs/52064315566). This is a local correctness result. [Existing work on authority histories and incomplete evidence](research/temporal-prior-art.md) limits what we can claim as new.

## Interleaved report releases

The [driver](cohortguard/temporal_demo.py) ran eight synthetic report recipes through each of two process engines, fresh Python processes and a warm fork parent. Each worker computed aggregates over 2 MiB per source. The broker recorded each generation before use, copied complete report bytes into escrow, and allowed releases between permission changes. Both runs used the same logical clock and the same sequence of operations.

| Report | What happened in each run | Audit outcome |
|---|---|---|
| early | Release at 8 preceded revocation of A1 at 11. An exact retry returned 8. | Authorized at release |
| pending | Captured before A1 revocation, first requested for release afterward. Registering A2 gave it no new rights. | Denied |
| independent | Captured from B at 16 before the worker read A2. A2 was revoked at 18. | Original B copy released at 22 |
| replacement | A2 was revoked between computation and private capture. | Denied |
| mixed | B remained authorized, but the worker had also seen A2. | Original denied, clean regeneration released at 27 |
| uncertain | Released at 32. A tracking fault for that retired epoch was reported at 37. An exact retry returned 32. | Disputed origin evidence |
| held | A pending copy belonged to the same disputed epoch. | Original denied, clean regeneration released at 40 |
| expiring | The logical clock reached the grant's expiry before the release check. | Denied |

Per engine, 12 calls produced five stored effects, five denials and two historical retries. Four effects had complete recorded authority and one was disputed. The late fault was injected deliberately. Discovering it cannot establish when tracking first became incomplete, prove a disclosure or recall the earlier effect. The final-state query used for the earlier batch protocol flags only `early` when applied to these traces. That protocol withheld every release until after all permission changes, so its original results retain their original scope.

The [trace](evidence/temporal/stream.json) includes both histories, recipes, acknowledgement observations and the two audits. The [archive](evidence/temporal/stream-ledgers.zip) contains the original SQLite files and separate call journals. A start with no returned result means the caller lacks confirmation. A unit test drops the response after the database commits and confirms that a retry recovers the original sequence without charging twice. A different test ends a subprocess before its transaction commits and verifies the ledger is unchanged on reopen.

## All orders of six operations

The [order experiment](scripts/temporal_orders.py) starts with two grants, one epoch and an A read. It permutes a B read, an A capture, two labeled attempts to release that same artifact, a B revocation and an epoch fault. The two attempts are deliberately interchangeable. This gives 720 labeled sequential orders, including many equivalent behaviors. All clock samples are equal. A separate prediction uses only positions in each permutation. It checks whether B was read before revocation and before capture, whether capture preceded the fault, and which attempt first satisfied the release conditions.

All [720 orders](evidence/temporal/summary.json) matched those predictions. The [1,440 attempts](evidence/temporal/attempt-counts.json) produced 162 new effects, 112 exact retries, 960 refusals for absent artifacts, 184 for unknown exposure and 22 for revoked origins. Twenty new effects had both origins and preceded B's revocation. Each order injected a fault for the only epoch, so all 162 new effects were authorized in the snapshot before discovery and then classified as disputed. [Each observation](evidence/temporal/orders.jsonl) includes the predicted decision, actual outcomes and sequence numbers. Temporary order ledgers were checked before deletion.

These permutations cover the specified operations in one epoch. They do not enumerate database internals or establish prevalence. Separate tests race two controller connections at the same clock value, abort a history insert for each of the eight mutation kinds, and reverse only two events in a copied ledger while leaving the effects and final grants unchanged. The auditor rejects that last fixture.

## How to reproduce

Use a clean checkout of the source revision above with Python 3.12, SQLite JSON functions and fresh output directories. The two process traces require Linux. The [environment record](evidence/temporal/environment.json) contains the container template and source and artifact hashes.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B -m scripts.temporal_orders --output work/orders
python3 -B -m cohortguard.temporal_demo --output work/stream
python3 -B -m cohortguard.temporal_audit work/stream/exec/ledger.sqlite
```

The last command intentionally returns **2** because one historical effect is disputed. The auditor returns **0** for a consistent history without disputed effects and **1** for invalid or unreadable evidence. To inspect the published results directly, extract the archive and supply either `exec/ledger.sqlite` or `fork/ledger.sqlite`.

## Trust and scope

[TemporalController](cohortguard/temporal.py) uses a fresh version 2 ledger. Older controllers reject it, and the temporal writer refuses version 1 databases. Every mutation and its event share a SQLite write transaction. All accepted reads are recorded even when an epoch has already read that source. Duplicate revocations, repeated faults and retries create no additional authority event. Direct release is disabled. The [auditor](cohortguard/temporal_audit.py) shares the storage format and independently reconstructs grants, active epochs, exposure at capture, faults, destination and expiry checks, exact effects and quota balances in one read snapshot. It retains the replay state and report bytes in memory.

The local monitor, ledger, clock, clean starts and input delivery remain trusted. Coordinated edits to history and data are outside this model. The attempt journal is diagnostic and cannot certify all refusals after a crash. The honest report workers share a container with the controller. This experiment does not establish hostile-worker containment or distributed delivery. Clock samples inside a transaction cannot prove that the storage commit completed before an expiry instant. The next experiment will test how deadlines and missing acknowledgements affect the count of legitimate work completed on time.
