# What can pausing a report recover?

Follow-up analysis of the [pending trial](../PENDING_RESULTS.md), base
`193ee991f61e107f0ed477193c5747b1e4a8be5f`. The ten Guard losses and the reported stall are
already known. Freeze these definitions before computing finer stage
breakdowns or insertion outcomes. This is an exploratory upper bound on
the same cases. No new performance trial and no independent validation set.

## Prior work

[Bertogna et al. 2010](https://retis.santannapisa.it/~giorgio/paps/2010/ecrts10-bertogna.pdf)
place permitted preemption points under fixed overhead and account for
indivisible sections. [Their 2011 study](https://retis.santannapisa.it/~giorgio/paps/2011/ecrts11.pdf)
allows overhead to vary by point. [Chandramouli et al.](https://badrish.net/papers/sigmod07.pdf)
address the cost of suspending and resuming a database query.
[Eberle, Megow and Schewior](https://arxiv.org/abs/1912.10769) study
throughput with commitments and slack. None of these observations makes
preemption, saved query state or deadline commitments novel. Here we ask
which customers lost relative to waiting could regain their deadlines
without displacing another timely customer after a permission decision.

## Evidence and interval definition

Replay all 350 ledgers and traces under the original protocol. Match
queue, scenario and repeat. Carry forward every measured reply, control
and failure without resampling. No new grants or reordered authorization
decisions are issued. Bind inputs to the [archive](../evidence/pending/raw.zip)
SHA-256 `d3f981d45f2afd0cf0ae47c37d9068401d2ce687cdfd2b67feb529b0ea62c245`.
Compare the original per-case rows and aggregate scores before analysis.
Use the independent publisher's settlement timestamp as visibility.

For a successful early dispatch strictly before visibility with reply
strictly after visibility, partition [visibility, reply) in integer ns.
There can be at most one such report per request. Count disjoint time
in compute and in each service writer stage from arrival to release,
with every remaining gap in other. Never add concurrent publisher time.
Distinguish the visibility location from subsequent work. Separately
record visibility inside a writer ticket, inside a transaction from
acquisition through commit, during compute and before a future writer
call. These flags may overlap. No pending launch means zero interval.
Preserve the unrelated and delayed controls, including losses.

For each lost ID (timely in Wait but late in this arm), bound the
opportunity by the remaining work after a possible cut. Only a later
reply can move earlier. Count it if the residual covers its lateness,
including equality. Count these distinct alternatives separately.

* Immediate is a deliberately impossible ideal that can even split a writer.
* Compute allows immediate interruption only if visibility is inside the
  compute event. This ignores practical chunk size and interruption cost.
* Boundary allows yielding before any service event beginning at or after
  visibility. Writer restricts this to non-compute calls. Also score each
  named event separately. Never interrupt a store call or an active writer.

## Preserve work and identities

The deletion bound alone can be misleading. Within the original serial
timeline, move only the tail of the early report to after any later
authorized report reply. All other elapsed segments remain in order and
keep their durations, including gaps and denied work. Charge a fixed cost
at pause and again at resume. Use 0, 0.1, 1 and 5 ms **per switch** as
illustrative sensitivity values. Include doing nothing. Preserve all
original timely IDs in this arm, including the deferred report. Maximize
the number of newly timely Wait identities, then prefer the earliest cut
and earliest reinsert position. Check the selected move against exhaustive
timeline reconstruction. Compare with a fixed reinsertion after the
first later reply, subject to the same constraints.

Run the same analysis on every rule. Require full replay, a second
standard-library recount of blocking, lost IDs and the three main
deletion bounds, and exact agreement with enumeration on every move.
Report all results, including no opportunity. If no deadline can be
recovered at an event boundary with zero overhead and full conservation,
do not advocate that maneuver on the strength of time subtraction alone.
If there is an opportunity, use it to select a focused follow-up. These
hindsight calculations hold durations fixed, include no estimate of a
worst case, and cannot authorize a release or establish a real speedup.
A real implementation must retain exposure, revalidate permissions and
measure its own overhead.
