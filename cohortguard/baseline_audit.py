"""Independent reconstruction of baseline choices, denials and store effects.

The temporal audit checks authority and all SQLite projections. This replay
checks which work was visible and which operations produced those projections.
It never calls the policy or the controller.
"""

from collections import Counter, deque
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from .baseline_cases import resolve
from .deadline import check
from .recovery_bench import source_hashes
from .report_fixture import compute_report, make_fixture
from .resources import summarize
from .temporal_audit import AuditError, audit_snapshot
from .wall_clock import STATE_KIB, bind_changes, pending_outcome, stored_outcome


def _ordered(*times):
    check(all(type(t) is int and t >= 0 for t in times) and list(times) == sorted(times),
          "invalid or overlapping intervals")


def _expected_slot(policy, source, revoked, slots):
    """Choose independently by eliminating ineligible workers first."""
    if source in revoked:
        return None, "withdrawn"
    eligible = [i for i in slots if not slots[i]["origins"] & revoked]
    if policy == "affinity":
        eligible = [i for i in eligible if slots[i]["origins"] == {source}]
    warm = [i for i in eligible if source in slots[i]["origins"]]
    if eligible:
        return max(warm or eligible, key=lambda i: (slots[i]["used"], -i)), "reuse"
    if len(slots) < 2:
        return min({0, 1} - slots.keys()), "start"
    return min(slots, key=lambda i: (slots[i]["used"], i)), "reset"


def _visible(case, row, arrivals, changes, done):
    tick, count = row["view_ns"], row["visible"]
    check(type(count) is int and 0 <= count <= len(arrivals), "invalid visible offer count")
    for i, event in enumerate(arrivals):
        dispatched = event["dispatched_ns"]
        check(dispatched <= tick if i < count else dispatched >= tick, "wrong arrival visibility")
    revoked = set(row["revoked"])
    check(row["revoked"] == sorted(revoked) and revoked <= changes.keys(), "unknown change")
    for source, change in changes.items():
        published = change["published_ns"]
        check(published <= tick if source in revoked else published >= tick, "wrong change visibility")
    ready = [o for o in case.plan.offers[:count] if o.task_id not in done]
    check(ready, "no visible task")
    # The fixed plan and publisher already order offers by arrival then index.
    expected = sorted(ready, key=lambda o: o.deadline)[0] if case.policy == "edf" else ready[0]
    check(row["task_id"] == expected.task_id, "wrong ready task")
    return expected, revoked


class _Replay:
    def __init__(self, db, case, raw):
        self.db, self.case = db, case
        self.audit = audit_snapshot(db)
        self.effects = {e["effect_id"]: e for e in self.audit["effects"]}
        self.events = [(seq, kind, json.loads(data)) for seq, kind, data in db.execute(
            "SELECT sequence,kind,data FROM authority_events ORDER BY sequence")]
        withdrawals = [(seq, data["job_id"]) for seq, kind, data in self.events if kind == "revoke"]
        self.changes = bind_changes(case.plan, raw["changes"], withdrawals)
        sources = sorted({o.source for o in case.plan.offers})
        self.prefix = len(sources)
        expected = [("register", dict(job_id=s, tenant="tenant", destination="report-store",
                                     byte_budget=100000, max_releases=10, expires_at=None))
                    for s in sources]
        check([(kind, data) for _, kind, data in self.events[:self.prefix]] == expected,
              "grant terms differ from the plan")
        self.slots = {}
        self.scored = {}
        self.values = {}
        self.last = 0
        self.costs = Counter()
        self.counts = Counter()

    def step(self, name):
        check(self.steps, f"missing {name}")
        row = self.steps.popleft()
        check(row["op"] == name, f"expected {name}")
        _ordered(self.last, row["begin_ns"], row["end_ns"])
        self.last = row["end_ns"]
        self.costs[name] += row["end_ns"] - row["begin_ns"]
        self.counts[name] += 1
        return row

    def transaction(self, name, expected_result, kind, **fields):
        step = self.step(name)
        end = step["prefix"]
        _ordered(self.prefix, end, len(self.events))
        mutations = [(n, k, d) for n, k, d in self.events[self.prefix:end] if k != "revoke"]
        check(len(mutations) == int(kind is not None), "unaccounted or missing mutation")
        earliest, latest = step["begin_ns"], step["end_ns"]
        if kind is not None:
            sequence, actual, event = mutations[0]
            check(sequence == end and actual == kind and all(event[k] == v for k, v in fields.items()),
                  "operation differs from ledger")
            for key in ("checked_at", "captured_at"):
                if key in event:
                    check(step["begin_ns"] <= event[key] <= step["end_ns"], "invalid check time")
                    # No competing writer can commit during this transaction.
                    # A clock reading inside it tightens both ordering bounds.
                    earliest = latest = event[key]
        revoked = set()
        for source, change in self.changes.items():
            if change["sequence"] <= end:
                check(change["invoked_ns"] <= latest, "future withdrawal in transaction")
                revoked.add(source)
            else:
                check(change["returned_ns"] >= earliest, "missing prior withdrawal")
        check(step["revoked"] == sorted(revoked) and step["result"] == expected_result,
              "transaction observation mismatch")
        self.prefix = end
        return step

    def prepare(self, slot, action):
        worker = f"slot-{slot}"
        if action == "start":
            self.step("create")
            epoch = 1
        elif action == "reset":
            old = self.slots[slot]["epoch"]
            self.transaction("retire", {"allowed": True, "reason": "worker_retired"}, "retire",
                             worker_id=worker, epoch=old)
            self.step("reset")
            epoch = old + 1
        else:
            return
        self.transaction("start", epoch, "start", worker_id=worker, epoch=epoch)
        self.slots[slot] = {"epoch": epoch, "origins": set()}

    def attempt(self, offer, index, action, attempt, number):
        task, source = offer.task_id, offer.source
        artifact = f"{task}-{number}"
        check(attempt["artifact_id"] == artifact and attempt["action"] == action, "wrong attempt")
        self.steps = deque(attempt["steps"])
        self.prepare(index, action)
        slot = self.slots[index]
        slot["used"] = len(self.scored) + 1
        binding = dict(worker_id=f"slot-{index}", epoch=slot["epoch"], job_id=source)
        check(self.steps, "missing read")
        denied = source in self.steps[0]["revoked"]
        self.transaction("read", dict(allowed=not denied, reason="job_revoked" if denied else "read_recorded"),
                         None if denied else "read", **binding)
        if denied:
            return "read_revoked", None
        scan = self.step("scan")
        origins = slot["origins"]
        check(scan["source_materialized"] is (source not in origins), "wrong cache reuse")
        origins.add(source)
        check(scan["retained"] == sorted(origins)
              and scan["retained_payload_bytes"] == len(origins) * STATE_KIB * 1024,
              "worker state differs from exposure")
        self.transaction("capture", dict(allowed=True, reason="captured", replayed=False,
                                         artifact_id=artifact), "capture", artifact_id=artifact, **binding)
        if (source, offer.work) not in self.values:
            self.values[source, offer.work] = compute_report(make_fixture(source, STATE_KIB), offer.work)
        payload, = self.db.execute("SELECT payload FROM escrow_artifacts WHERE artifact_id=?",
                                   (artifact,)).fetchone()
        expected = dict(source=source, task_id=task, marker="SYNTHETIC_" + source,
                        value=self.values[source, offer.work])
        check(payload == json.dumps(expected, sort_keys=True).encode(), "wrong synthetic aggregate")
        check(self.steps, "missing release")
        blocked = origins.intersection(self.steps[0]["revoked"])
        if blocked:
            self.transaction("commit", dict(allowed=False, reason="source_revoked", replayed=False,
                                            effect_id=task), None)
            return ("required_revoked" if source in blocked else "collateral"), None
        effect = self.effects.get(task)
        check(effect and effect["artifact_id"] == artifact, "wrong stored artifact")
        reply = self.transaction("commit", dict(allowed=True, reason="committed", replayed=False,
                                                effect_id=task, sequence=effect["sequence"]),
                                 "commit", effect_id=task, artifact_id=artifact, destination="report-store")
        check(effect["sequence"] == reply["prefix"], "wrong effect sequence")
        score = stored_outcome(offer, effect, origins, self.changes, reply["begin_ns"], reply["end_ns"])
        score.update(sequence=effect["sequence"], ack_ns=reply["end_ns"], origins=sorted(origins))
        return "stored", score

    def dispatch(self, row, arrivals):
        _ordered(self.last, row["view_ns"], row["selected_ns"])
        self.last = row["selected_ns"]
        self.costs["policy"] += self.last - row["view_ns"]
        offer, revoked = _visible(self.case, row, arrivals, self.changes, self.scored)
        index, action = _expected_slot(self.case.policy, offer.source, revoked, self.slots)
        check((index, action) == (row["slot"], row["action"]), "wrong worker choice")
        disposition, score = "withdrawn", None
        attempts = row["attempts"]
        for number, attempt in enumerate(attempts):
            check(index is not None and (number == 0 or number == 1 and disposition == "collateral"),
                  "unjustified attempt")
            disposition, score = self.attempt(offer, index, action if not number else "reset",
                                              attempt, number)
            check(not self.steps, "unexpected operation")
        check((index is None) == (not attempts) and disposition != "collateral"
              and disposition == row["disposition"], "missing work or wrong disposition")
        _ordered(self.last, row["end_ns"])
        self.last = row["end_ns"]
        if score is None:
            score = dict(timing=pending_outcome(offer, self.changes), confirmed=False, credited=False)
        self.scored[offer.task_id] = dict(task_id=offer.task_id, source=offer.source, admitted=True,
                                         disposition=disposition, repaired=len(attempts) == 2, **score)

    def finish(self, raw):
        arrivals = raw["arrivals"]
        offers = self.case.plan.offers
        check(len(offers) == len(arrivals) == len(raw["decisions"]), "omitted offer")
        prior = 0
        for offer, arrival in zip(offers, arrivals):
            check(arrival["task_id"] == offer.task_id and arrival["scheduled_ns"] == offer.arrival,
                  "wrong offer")
            prior = max(prior, offer.arrival)
            _ordered(prior, arrival["dispatched_ns"])
            prior = arrival["dispatched_ns"]
        for decision in raw["decisions"]:
            self.dispatch(decision, arrivals)
        check({k for k, row in self.scored.items() if row["disposition"] == "stored"} ==
              self.effects.keys(), "extra store effects")
        check(all(kind == "revoke" for _, kind, _ in self.events[self.prefix:]), "unconsumed history")
        _ordered(0, raw["setup_ns"])
        _ordered(self.last, raw["shutdown_begin_ns"], raw["shutdown_end_ns"])
        check(all(c["published_ns"] <= raw["shutdown_begin_ns"] for c in self.changes.values()),
              "incomplete revocation")
        rows = [self.scored[o.task_id] for o in offers]
        summary = dict(offered=len(offers), admitted=len(offers), stored=len(self.effects),
                       confirmed=sum(r["confirmed"] for r in rows), credited=sum(r["credited"] for r in rows),
                       repairs=sum(r["repaired"] for r in rows),
                       timing=dict(Counter(r["timing"] for r in rows)))
        return dict(summary=summary, offers=rows, changes=self.changes, audit=self.audit,
                    serial_cost_ns=dict(self.costs), operation_counts=dict(self.counts))


def reconcile(directory, case, raw):
    """A successful case requires a complete trace, one consistent snapshot and counters."""
    check(raw["case"] == case.name and raw["manifest"] == case.manifest(), "case manifest mismatch")
    journal = (directory / "decisions.jsonl").read_text().splitlines()
    check([json.loads(line) for line in journal] == raw["decisions"], "inconsistent journal")
    uri = (directory / "ledger.sqlite").resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            result = _Replay(db, case, raw).finish(raw)
    except (sqlite3.Error, KeyError, IndexError, TypeError) as error:
        raise AuditError(f"incomplete baseline evidence: {error}") from error
    resources = summarize(raw["before"], raw["after"])
    if resources["limits"] != {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64}:
        raise ValueError("resource limits changed")
    if resources["cpu_delta_usec"] <= 0 or any(raw["after"]["memory.events"].get(k, 0)
                                               for k in ("oom", "oom_kill", "oom_group_kill")):
        raise ValueError("invalid CPU sample or out of memory")
    return dict(result, resources=resources)


def verify(directory, name):
    raw = json.loads((directory / "observations.json").read_text())
    current = source_hashes()
    check(raw["complete"] is True and raw["source_sha256"]
          and all(current.get(k) == v for k, v in raw["source_sha256"].items()),
          "incomplete case or different source")
    result = reconcile(directory, resolve(name), raw)
    check(result == json.loads((directory / "results.json").read_text()), "different scores")
    return result
