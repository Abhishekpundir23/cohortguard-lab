# Permission-change preservation experiment

The candidate mechanism chooses where to start clean workers so a later permission change causes less collateral recomputation. It preserves already-captured authorized reports, rejects contaminated bytes, and regenerates still-authorized work from clean inputs. This is a working research hypothesis, not an established new invention or production firewall.

## Workload and trust boundary

One sequential report server processes a known queue of independent reports. Each report requires one immutable source grant. All grants initially permit a common report recipient; reports are held behind a batch commit barrier. Revocation cancels reports that actually require the revoked source. Other reports remain legitimate, even if their first output was contaminated by retained data. This common-recipient workload is distinct from the earlier cross-tenant-sink fixture.

The trusted broker records input exposure before delivery. The escrow copies complete bytes and the full accumulated exposure at that instant. It accepts no worker-provided origin claims. If output A was captured before source B was delivered, later exposure to B cannot change those stored bytes. An A output captured after reading B must retain B in its source set, even if the worker says it used only A.

```mermaid
flowchart LR
    Earlier["A report captured with sources {A}"] -->|B revoked| Preserve[Keep immutable authorized bytes]
    Later["A report captured with sources {A, B}"] -->|B revoked| Hold[Hold contaminated bytes]
    Hold --> Replay[Recompute from A in a clean worker]
    Preserve --> Gate[Recheck authority at atomic commit]
    Replay --> Gate
```

`EscrowController.commit_artifact` rechecks every captured source's current revocation, expiry, destination and budgets in the same SQLite transaction as the actual report insertion. Worker retirement prevents new captures but does not destroy earlier escrow. Unknown provenance invalidates all pending artifacts from that epoch, including late-discovered faults. Immutable grants cannot be resurrected with the same ID. The SQLite store is the protected effect; no remote-delivery guarantee is implied.

All ledger mutations after enabling escrow must use `EscrowController`. The broker, store, host, reset implementation and operator remain trusted. The API is for the coordinator, not a worker-accessible control plane. There is no classifier, permission prediction, or newly designed cryptography.

## Exact candidate objective

The planner sees only the currently queued reports in their fixed order and calibrated task/reset costs. It does not see future revocation choices. For a chosen partition, each output inherits the sources earlier in its own clean epoch, including its own source.

For each possible single revoked source `g`, count the recomputation costs of reports whose captured exposure includes `g` but whose required source is different. These reports remain authorized. Repairs share a currently authorized epoch: if the last live epoch still contains `g`, add one reset; otherwise reuse it. Sources all authorize the common sink, so resetting for every repair would be an unnecessarily weak baseline.

The objective is:

```text
initial reset cost + max_over_possible_revoked_sources(
    authorized collateral recomputation cost
    + one clean reset only when the final epoch is contaminated and repair is needed
)
```

The implementation enumerates all contiguous partitions of at most 16 tasks, optionally constrained by a reset budget. The measured comparison uses no arbitrary reset-budget handicap for reset-per-task. Source-wise losses accumulate across all epochs; a scalar best-prefix dynamic program would generally be incorrect. Ties prefer lower worst repair cost, then fewer resets, then lexicographic cuts. Independent tests check the result against a per-revocation oracle.

This is an exact finite implementation of an experimental loss function. Generic minimax optimization, process isolation, labeled caches, output escrow and selective replay are established ideas. The [research note](research/permission-preservation.md) records their overlap. The implemented objective strengthens the note's initial proposal by charging resets and allowing shared repair. Neither the enumerator nor a favorable synthetic result proves unique invention.

## Comparisons

Every policy gets the same escrow granularity, grants, commit checks, report order and shared-repair rule:

| Policy | Initial reset placement |
|---|---|
| `reset_each` | Every report gets a clean epoch. Zero collateral exposure in this workload. |
| `source_boundary` | Reset whenever adjacent tasks have different sources; this is not a tenant pool. |
| `fixed_pairs` | Two tasks per epoch. |
| `reactive_only` | Keep the worker until an observed authority conflict requires reset. |
| `minimax` | Exact partition minimizing the stated objective using measured cost estimates. |

All five policies can run over real fresh Python processes, a warm fork template, and the unchanged upstream Groundhog snapshot/restore manager. The fork template never reads tenant input. Its children execute the honest fixture; they are not hardened against attacking the parent or forging protocol messages. These process measurements do not establish arbitrary-compromise isolation. The separate Docker demonstration verifies the modeled retained-data proposals at the restricted container boundary.

The Groundhog wrapper checkpoints before any source input, emits a ready event after restoration, and receives one task at a time to prevent buffered future input. It loads the real upstream shim; no simulation is labeled Groundhog. The trusted benchmark checks retained fixture state and output contents. A high restoration budget allows adaptive measured resets; the experiment terminates the process group after recording measurements. Official upstream tests separately check normal termination and exact restoration counters.

The native workflow builds upstream commit `7dcd203c3e4701b0530e548925852e229263a2a8` separately. On the disposable GitHub-hosted x86 runner it applies upstream's prescribed `cap_sys_ptrace,cap_sys_admin` to that binary and removes them on exit. It does not change the local Mac's kernel settings. Groundhog source is MIT-licensed and not vendored into this repository.

## Run

Portable policy/escrow/planner tests:

```sh
python3 -m unittest discover -s tests -v
```

Actual restricted Docker preservation demonstration (requires a cached Linux Python image):

```sh
python3 -m cohortguard.preservation_smoke --output work/preservation
```

Measured Linux process comparison without Groundhog:

```sh
python3 -m cohortguard.recovery_bench --output work/recovery --engines exec,fork
```

Measured native Linux comparison with a separately built upstream checkout:

```sh
python3 -m cohortguard.recovery_bench --output work/recovery-gh \
  --groundhog-launcher /path/to/groundhog/build/groundhog-launcher \
  --groundhog-library /path/to/groundhog/build/groundhog-tracee-lib.so
```

Alternatively dispatch **Groundhog native baseline** in GitHub Actions. Its artifact contains environment details, pinned upstream commit/license, build logs, official test observations, every synthetic ledger and the shared-workload results. Output directories must be new. A missing or failed Groundhog backend is recorded as unavailable and the command fails; it never silently substitutes another engine.

The harness journals each started/completed/failed case and saves incremental results. A reset failure remains a failed case and makes the run fail. Timings in an incomplete run describe completed cases only and cannot establish an unconditional performance advantage. The separate interpreter and FFI diagnostic workflows narrow compatibility failures; they explicitly do not run or pass the full upstream suite. FFI diagnostics can select `COHORTGUARD_SHIM_LOADER=CDLL` or `PyDLL`, recorded in evidence, without changing upstream source.

## Reading the results

The finite corpus contains four six-report queues and five event profiles: no change, late first/last-source revocation, revocation after computation but before capture, and two permission changes. Some event profiles coincide for a single-source queue. Two default repeats improve observability but are not independent attacks. Cases are shuffled within each engine; engine order is fixed, so within-engine policy comparisons are the primary comparison.

The planner is optimized for one change at the final barrier; mid-queue and multiple changes test behavior outside that objective. All events occur before the final commit phase. Reports already released before a revocation are outside this experiment; their bytes cannot be recalled. No deadlines or tenant fairness are optimized. Commit times are batch-relative observations, not request latency SLAs.

Full completion time includes fresh database/grant setup, process startup, planning and store operations. Post-start time excludes initial database/startup but includes planning. Expected arithmetic is precomputed outside timing. Worker-reported compute CPU and peak RSS omit the manager/controller; they cannot establish equal-total-resource efficiency. The native workload is pinned to one allowed CPU; no memory limit is imposed there. Calibration has five samples per task size, is reported separately, and is not future-event knowledge. The workload changes only small marker dictionaries, not a production memory footprint.

Claims require actual outcomes, including losses: lower modeled worst-case replay does not imply faster measured completion. Groundhog-per-report or warm fork may already be cheap enough to win. REWIND, FaasCamp and tenant pools are prior art but are not labeled as executed implementations in this experiment.
