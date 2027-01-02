# Serving reports while a permission change is pending

Frozen before scoring, starting from ac15567fcc48a35b0e00f7014e031ca3a47ea9d7. Does the broker have time
to finish other work while waiting for a withdrawal decision, without losing
any customer who would receive a timely report under strict waiting?

## Prior art and claim boundary

[Feitelson and Mu'alem Weil](https://www.cs.umd.edu/~hollings/cs818z/s99/papers/feitelson.pdf)
compare backfilling that protects the head of a queue with protecting the
whole queue. [Jeffay, Stanat and Martel](https://www.cs.unc.edu/~jeffay/papers/RTSS-91.pdf)
study nonpreemptive scheduling without inserted idle time.
[Nasri and Fohler](https://doi.org/10.1109/ECRTS.2016.11) study intentional
idling with nonpreemptive EDF. Here we protect the identities that meet
deadlines after either resolution of a pending permission change, including
changes to the required recovery work. Earlier starts and a larger total
count are insufficient tests. This is a candidate distinction. No claim
of novelty, deployment security or comparison with failed Groundhog runs.

## Common contract

Use the first 128 development queues from route_inputs for modeled work.
Keep the 128 reserved queues untouched. Six customers A through F have the
original 4–8 MiB synthetic report sources and relative deadlines. For A's
group use certified totals V, otherwise detail D. Start A first and record
its three grants before the first handoff. The publisher acts independently.
A matching notice withholds input. Only a durable withdrawal removes
authority. Park retains the exposed epoch, cancel retires it. Recheck at
transfer and release. On lost V retire and retry D in a fresh epoch if still
authorized. A customer withdrawal disallows both representations. After
resolution finish A first, then remaining customers by deadline and index.
No sleeping with a transaction open. All arms get the same FIFO writer,
visibility, representations, grants, escrow and recovery opportunities.

The first transfer decision sets the resolution clock origin. A plan gets
only the queue, rule and matching notice, never a future outcome or time.
Launch only disjoint jobs and only while resolution is still invisible.
Finish each launched report nonpreemptively. Resolve first on ties.

* Wait parks and does no early work.
* Cancel immediately retires A and uses all eligible jobs in earliest
  deadline order (EDF). Restart A if authorized.
* Eager parks and uses the same eligible EDF order.
* Slack parks and uses the longest EDF prefix whose full service plus A's
  remaining authorized work still fits A's deadline in either outcome.
* Guard parks and maximizes the number of early jobs, then their total
  service, then prefers the lexicographically earliest (deadline, index)
  sequence. For every nonnegative integer nanosecond of resolution and
  either outcome, preserve every timely wait identity in the cost model.
  Check against independently enumerated orders.

## Model and process test

Assume an illustrative 10 ms opening through first refusal, 1 ms dispatch
for every rule, V service 27 ms and D service 27 + 2 per MiB in ms. Resuming
A after abort costs 17 ms. Retiring A costs 5 ms on withdrawal or immediate
cancel. Restart pays full service. Other withdrawn V routes pay 10 ms for
failed observation and retirement before D. For both A and its V notice,
score abort and withdrawal from 0 through 220 ms inclusive in 2 ms steps.
These costs are hypotheses. Use actual elapsed service and planning on Linux,
with no artificial work delays.

[Registry](../evidence/pending/cases.jsonl) SHA-256
`ed5c6ec6aceb4a67c8da7c9d7121984409fa782e345df1e3a58c78eb1f4e16b0`.
Queues 0 and 6 give different A deadlines and opposite groups. Five repeats,
each rule once per position per history. Withdraw A's V at 12, 70 and 152 ms,
abort its notice at 140 ms, withdraw customer A at 162 ms, revoke unused D of
A's group at 15 ms, or withdraw V before transfer with notice 12 ms later.
For the unrelated case proceed immediately. For the delayed case wait for
publication before retry. Targets are earliest publication times. Record
actual visibility including writer delay. Use the storage study's pinned
Linux image, bind ledgers, one CPU quota, 256 MiB and 64 tasks. Retain both
queues' sources throughout. Charge from before A starts until all replies
and publication complete. Report setup and ingestion separately.

## Decision

Require complete replay of all 350 cases, correct outputs, zero missing,
disputed or forbidden effects, independent recount agreement and exact
oracle agreement. Compare timely effect reply IDs at original deadlines
within each matched queue, history and repeat. Report replies by publisher
visibility separately. For each rule pool absolute relative deviations of
request wall time from each queue/history's five-repeat median. Require
nearest-rank p90 at most 6% for every arm. Require zero lost timely IDs and
positive gains against wait in both model and measurements. For a distinctive
win also require decisions that differ from simpler alternatives and more
timely replies than each, reporting all pairwise losses. Retain all failures.
No reruns to replace a noisy result.
