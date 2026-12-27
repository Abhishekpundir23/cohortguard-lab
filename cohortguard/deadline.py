"""Read-only accounting for a serialized, non-expiring report fixture.

Only the temporal ledger determines which effects exist. The trusted test
schedule supplies tick order and the broker records delivery of replies.
Neither clock nor this evaluator participates in release decisions.
"""

from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sqlite3

from .recovery import Task
from .report_fixture import CONTROL_BYTES, compute_report, make_fixture
from .temporal_audit import AuditError, audit_snapshot


@dataclass(frozen=True)
class Offer(Task):
    """source is an immutable grant generation in this single-input fixture."""

    arrival: int
    deadline: int

    def recipe(self, state_kib):
        return dict(asdict(self), input_version=f"report-v1/{self.source}/{state_kib}KiB")


def check(condition, message):
    if not condition:
        raise AuditError(message)


def classify(*, deadline, revoked_at, original_call_at, ack_at):
    """Only the call that created the stored effect supplies original_call_at."""
    if original_call_at is not None:
        check(revoked_at is None or original_call_at < revoked_at, "release after revocation")
        if ack_at is None:
            # Even without a response we can prove a miss if the original
            # request itself did not begin until after the deadline.
            return "missed" if original_call_at > deadline else "unknown"
        check(ack_at >= original_call_at, "reply before request")
        return "on_time" if ack_at <= deadline else "late"
    check(ack_at is None, "acknowledgment without a stored effect")
    return "canceled" if revoked_at is not None and revoked_at <= deadline else "missed"


def _summary(rows):
    outcomes = Counter(row["outcome"] for row in rows)
    confirmed = sum(row["outcome"] == "on_time" and row["authority"] == "authorized"
                    for row in rows)
    admitted = sum(row["admitted"] for row in rows)
    return {
        "offered": len(rows), "admitted": admitted, "rejected": len(rows) - admitted,
        "stored": sum(row["sequence"] is not None for row in rows),
        "missing_original_acks": sum(row["sequence"] is not None and row["original_ack_at"] is None
                                     for row in rows),
        "confirmed_on_time": confirmed,
        "disputed": sum(row["authority"] == "disputed" for row in rows),
        "on_time_per_offered": confirmed / len(rows),
        "on_time_per_admitted": confirmed / admitted if admitted else None,
        "misses": outcomes["late"] + outcomes["missed"],
        "outcomes": dict(outcomes),
    }


def _report_bytes(offer, state_kib):
    value = compute_report(make_fixture(offer.source, state_kib), offer.work)
    payload = {"task_id": offer.task_id, "source": offer.source,
               "marker": "SYNTHETIC_" + offer.source, "value": value}
    return json.dumps(payload, sort_keys=True).encode()


def _timeline(db, schedule, steps):
    """Partition the ledger by observed sequence boundaries in this serial run."""
    events = [(kind, json.loads(data)) for kind, data in db.execute(
        "SELECT kind,data FROM authority_events ORDER BY sequence")]
    check(len(steps) == len(schedule), "incomplete schedule")
    previous_tick = previous_ns = sequence = 0
    for (tick, op, target), step in zip(schedule, steps):
        check((step["tick"], step["op"], step["target"]) == (tick, op, target),
              "step differs from fixed schedule")
        check(type(step["tick"]) is int and tick >= previous_tick, "clock regression")
        check(type(step["begin_ns"]) is type(step["end_ns"]) is int
              and previous_ns <= step["begin_ns"] <= step["end_ns"], "elapsed time regression")
        previous_tick, previous_ns = tick, step["end_ns"]
        end = step["sequence_after"]
        check(type(end) is int and sequence <= end <= len(events), "invalid sequence boundary")
        check(("decision" in step) == (op == "reply"), "unexpected or missing reply")
        yield step, events[sequence:end]
        sequence = end
    check(sequence == len(events), "unaccounted events")


class _Calls:
    """Keep the effect-producing call distinct from subsequent replies."""

    def __init__(self):
        self.pending = {}
        self.originals = {}
        self.attempts = []

    def start(self, step, delta, artifact, origins, revocations):
        task = step["target"]
        check(task not in self.pending, "overlapping calls for one report")
        check(step["artifact_id"] == artifact and step["destination"] == "report-store",
              "call binding mismatch")
        if delta:
            check(len(delta) == 1 and delta[0][0] == "commit", "unexpected release event")
            commit = delta[0][1]
            check(commit["effect_id"] == task and commit["artifact_id"] == artifact
                  and commit["checked_at"] == step["tick"], "wrong effect, artifact or check time")
            reason, sequence = "committed", step["sequence_after"]
        elif task in self.originals:
            check(artifact == self.originals[task]["artifact_id"], "changed retry binding")
            reason, sequence = "already_committed", self.originals[task]["sequence"]
        else:
            # This fixture's only expected refusals are revoked captured origins.
            check(origins.intersection(revocations), "unexplained refusal")
            reason, sequence = "source_revoked", None
        attempt = {"task_id": task, "artifact_id": artifact, "tick": step["tick"],
                   "reason": reason, "origins": sorted(origins), "sequence": sequence,
                   "reply_at": None}
        if reason == "committed":
            self.originals[task] = attempt
        self.pending[task] = attempt
        self.attempts.append(attempt)

    def finish(self, step):
        task = step["target"]
        check(task in self.pending, "reply without call")
        attempt = self.pending.pop(task)
        if step["op"] == "drop":
            return
        expected = {"effect_id": task, "allowed": attempt["sequence"] is not None,
                    "reason": attempt["reason"], "replayed": attempt["reason"] == "already_committed"}
        if expected["allowed"]:
            expected["sequence"] = attempt["sequence"]
        check(step["decision"] == expected, "reply does not match effect history")
        attempt["reply_at"] = step["tick"]


def _reconcile(db, offers, schedule, trace, state_kib):
    audit = audit_snapshot(db)
    catalog = {offer.task_id: offer for offer in offers}
    check(len(catalog) == len(offers) > 0, "duplicate or empty catalog")
    check(trace["offers"] == [offer.recipe(state_kib) for offer in offers], "changed offer catalog")
    grants = {offer.source for offer in offers}
    terms = set(db.execute("SELECT job_id,tenant,destination,byte_budget,max_releases,expires_at FROM jobs"))
    check(terms == {(source, "tenant", "report-store", 100000, 10, None) for source in grants},
          "unexpected grant terms")
    artifacts = {key: (source, payload) for key, source, payload in db.execute(
        "SELECT artifact_id,job_id,payload FROM escrow_artifacts")}
    origins = {key: set() for key in artifacts}
    for key, source in db.execute("SELECT artifact_id,source_job_id FROM escrow_sources"):
        origins[key].add(source)

    admissions, revocations, current = {}, {}, {}
    calls = _Calls()
    epoch = 0
    for step, delta in _timeline(db, schedule, trace["steps"]):
        op, target, tick = step["op"], step["target"], step["tick"]

        def expect(*kinds):
            check([kind for kind, _ in delta] == list(kinds), f"ledger mismatch at {op} {target}")

        if op in ("setup", "reset"):
            if op == "setup":
                expect(*(["register"] * len(grants)), "start")
            else:
                expect("retire", "start")
            epoch += 1
            check(delta[-1][1] == {"worker_id": "reports", "epoch": epoch}, "unexpected worker")
        elif op in ("admit", "reject"):
            expect()
            check(target in catalog and target not in admissions and catalog[target].arrival == tick,
                  "missing, duplicate or mistimed admission")
            admissions[target] = op == "admit"
        elif op == "revoke":
            expect("revoke")
            check(delta[0][1]["job_id"] == target, "wrong revocation generation")
            revocations[target] = {"tick": tick, "sequence": step["sequence_after"]}
        elif op == "fault":
            expect("fault")
            check(delta[0][1]["epoch"] == epoch, "wrong fault epoch")
        else:
            check(admissions.get(target), "work on a rejected or absent offer")
            offer = catalog[target]
            if op in ("capture", "repair"):
                expect("read", "capture")
                read, capture = delta[0][1], delta[1][1]
                artifact = capture["artifact_id"]
                check(read["job_id"] == capture["job_id"] == offer.source
                      and read["checked_at"] == capture["captured_at"] == tick
                      and artifact == f"{op}-{target}", "capture binding mismatch")
                check(artifacts[artifact] == (offer.source, _report_bytes(offer, state_kib)),
                      "captured report differs from recipe")
                expected_bytes = len(origins[artifact]) * (state_kib * 1024 or CONTROL_BYTES)
                check(step["retained_payload_bytes"] == expected_bytes, "retained input mismatch")
                current[target] = artifact
            elif op == "call":
                artifact = current[target]
                calls.start(step, delta, artifact, origins[artifact], revocations)
            elif op in ("reply", "drop"):
                expect()
                calls.finish(step)
            else:
                raise AuditError("unknown operation")

    check(not calls.pending and admissions.keys() == catalog.keys(), "incomplete attempts or admissions")
    check(all(0 <= offer.arrival <= offer.deadline <= schedule[-1][0] for offer in offers),
          "invalid or unfinished observation window")
    effects = {row["effect_id"]: row for row in audit["effects"]}
    check(effects.keys() == calls.originals.keys(), "unaccounted effects")
    rows = []
    for task, offer in catalog.items():
        effect = effects.get(task, {})
        original = calls.originals.get(task, {})
        revoked = revocations.get(offer.source, {})
        check(effect.get("sequence") == original.get("sequence"), "wrong original sequence")
        outcome = classify(deadline=offer.deadline, revoked_at=revoked.get("tick"),
                           original_call_at=original.get("tick"), ack_at=original.get("reply_at"))
        rows.append(dict(offer.recipe(state_kib), admitted=admissions[task],
                         rejection=None if admissions[task] else "scripted_capacity",
                         required_revoked_at=revoked.get("tick"), sequence=effect.get("sequence"),
                         authority=effect.get("status"), original_call_at=original.get("tick"),
                         original_ack_at=original.get("reply_at"), outcome=outcome))
    per_source = {source: _summary([row for row in rows if row["source"] == source])
                  for source in sorted(grants)}
    return {"summary": _summary(rows), "by_generation": per_source, "offers": rows,
            "attempts": calls.attempts, "revocations": revocations, "audit": audit}


def reconcile(path, offers, schedule, trace, state_kib):
    """Compare trusted logical observations with one snapshot of the actual store."""
    try:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            return _reconcile(db, offers, schedule, trace, state_kib)
    except (KeyError, TypeError, sqlite3.Error, OSError) as error:
        raise AuditError(f"invalid deadline evidence: {error}") from error
