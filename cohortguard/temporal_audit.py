"""Independent replay of ordered authority records for the local escrow ledger.

Only committed mutations are reconstructed. A late tracking fault disputes the
origins of earlier effects from its epoch. Ordinary later revocation leaves their
historical authorization intact. The monitor and its database remain trusted.
"""

from collections import Counter
from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import sqlite3

from .history_schema import verify_layout


class AuditError(ValueError):
    """The evidence is incomplete, inconsistent or shows an invalid decision."""


_FIELDS = {
    "register": "job_id tenant destination byte_budget max_releases expires_at",
    "start": "worker_id epoch",
    "retire": "worker_id epoch",
    "read": "worker_id epoch job_id checked_at",
    "revoke": "job_id",
    "fault": "worker_id epoch",
    "capture": "artifact_id worker_id epoch job_id payload_sha256 captured_at",
    "commit": "artifact_id effect_id destination checked_at",
}


def _require(condition, reason):
    if not condition:
        raise AuditError(reason)


def _unique_keys(pairs):
    data = dict(pairs)
    _require(len(data) == len(pairs), "duplicate event field")
    return data


def _decode(kind, raw):
    _require(kind in _FIELDS and isinstance(raw, str), "unsupported event")
    event = json.loads(raw, object_pairs_hook=_unique_keys)
    _require(isinstance(event, dict) and set(event) == set(_FIELDS[kind].split()),
             "unexpected event fields")
    for key, value in event.items():
        if key in ("epoch", "byte_budget", "max_releases"):
            minimum = 1 if key == "epoch" else 0
            valid = type(value) is int and minimum <= value < 2**63
        elif key == "expires_at" and value is None:
            continue
        elif key.endswith("_at"):
            valid = type(value) in (float, int) and math.isfinite(value)
        else:
            limit = 2048 if key == "destination" else 255
            valid = (isinstance(value, str) and 0 < len(value) <= limit
                     and value.strip() == value
                     and all(ord(c) >= 32 and ord(c) != 127 for c in value))
        _require(valid, f"invalid {key} in {kind}")
    return event


def _match(db, table, columns, expected):
    # Column and table names here are fixed by this module.
    cursor = db.execute(f"SELECT {columns} FROM {table}")
    _require(Counter(cursor) == Counter(expected), f"history mismatch in {table}")


class _Replay:
    def __init__(self, db):
        self.db = db
        self.jobs = {}
        self.epochs = {}
        self.retired = set()
        self.reads = {}
        self.faults = {}
        self.artifacts = {}
        self.origins = {}
        self.effects = {}
        self.bindings = {}

    def grant(self, job_id, checked_at):
        _require(job_id in self.jobs, "unknown grant")
        job = self.jobs[job_id]
        _require(not job["revoked"], "revoked grant")
        _require(job["expires_at"] is None or checked_at < job["expires_at"],
                 "expired grant")
        return job

    def apply(self, seq, kind, data):
        if kind == "register":
            job = data["job_id"]
            _require(job not in self.jobs, "duplicate grant generation")
            self.jobs[job] = dict(data, revoked=0, bytes_used=0, releases_used=0)
        elif kind == "revoke":
            job = data["job_id"]
            _require(job in self.jobs and not self.jobs[job]["revoked"], "invalid revocation")
            self.jobs[job]["revoked"] = 1
        elif kind == "commit":
            self.commit(seq, data)
        else:
            worker, epoch = data["worker_id"], data["epoch"]
            pair = (worker, epoch)
            current = self.epochs.get(worker, 0)
            if kind == "start":
                _require(epoch == current + 1, "invalid epoch succession")
                self.epochs[worker] = epoch
                self.reads[pair] = set()
            elif kind == "fault":
                _require(pair not in self.faults and (epoch == current or self.reads.get(pair)),
                         "invalid tracking fault")
                self.faults[pair] = seq
            else:
                _require(epoch == current and pair not in self.retired, "inactive epoch")
                if kind == "retire":
                    self.retired.add(pair)
                elif kind == "read":
                    self.grant(data["job_id"], data["checked_at"])
                    self.reads[pair].add(data["job_id"])
                elif kind == "capture":
                    self.capture(pair, data)

    def capture(self, pair, data):
        artifact = data["artifact_id"]
        job = data["job_id"]
        _require(artifact not in self.artifacts, "duplicate capture")
        _require(pair not in self.faults and job in self.reads[pair], "invalid capture")
        row = self.db.execute(
            "SELECT payload FROM escrow_artifacts WHERE artifact_id=?", (artifact,)
        ).fetchone()
        _require(row and isinstance(row[0], bytes) and len(row[0]) <= 65536,
                 "missing or invalid artifact payload")
        payload = row[0]
        _require(hashlib.sha256(payload).hexdigest() == data["payload_sha256"],
                 "artifact payload differs from capture")
        # A later read cannot retroactively add an origin to a frozen artifact.
        self.origins[artifact] = frozenset(self.reads[pair])
        self.artifacts[artifact] = (artifact, *pair, job, payload, len(self.origins[artifact]),
                                    data["captured_at"])

    def commit(self, seq, data):
        artifact, effect = data["artifact_id"], data["effect_id"]
        _require(artifact in self.artifacts and effect not in self.effects, "invalid effect binding")
        _, worker, epoch, job_id, payload, _, _ = self.artifacts[artifact]
        _require((worker, epoch) not in self.faults, "new effect from disputed epoch")
        now, sink = data["checked_at"], data["destination"]
        for source in self.origins[artifact]:
            grant = self.grant(source, now)
            _require(grant["destination"] == sink, "wrong destination")
            grant["bytes_used"] += len(payload)
            _require(grant["bytes_used"] <= grant["byte_budget"], "exceeded byte budget")
        claimed = self.jobs[job_id]
        claimed["releases_used"] += 1
        _require(claimed["releases_used"] <= claimed["max_releases"], "exceeded release limit")
        self.effects[effect] = (effect, worker, epoch, job_id, sink, payload, now, "cohort")
        self.bindings[effect] = (artifact, seq)

    def reconcile(self):
        fields = ("job_id", "tenant", "destination", "byte_budget", "max_releases",
                  "expires_at", "revoked", "bytes_used", "releases_used")
        _match(self.db, "jobs", ",".join(fields),
               (tuple(job[k] for k in fields) for job in self.jobs.values()))
        _match(self.db, "workers", "worker_id,epoch,active,unknown",
               ((worker, epoch, int((worker, epoch) not in self.retired),
                 int((worker, epoch) in self.faults)) for worker, epoch in self.epochs.items()))
        _match(self.db, "exposures", "worker_id,epoch,source_job_id",
               ((*pair, source) for pair, sources in self.reads.items() for source in sources))
        _match(self.db, "escrow_epoch_faults", "worker_id,epoch", self.faults.keys())
        _match(self.db, "escrow_artifacts",
               "artifact_id,worker_id,epoch,job_id,payload,source_count,captured_at",
               self.artifacts.values())
        _match(self.db, "escrow_sources", "artifact_id,source_job_id",
               ((artifact, source) for artifact, sources in self.origins.items() for source in sources))
        _match(self.db, "effects", "effect_id,worker_id,epoch,job_id,destination,payload,created_at,mode",
               self.effects.values())
        _match(self.db, "escrow_effects", "effect_id,artifact_id",
               ((effect, artifact) for effect, (artifact, _) in self.bindings.items()))

    def results(self, count):
        effects = []
        for effect, (artifact, seq) in self.bindings.items():
            fault = self.faults.get(self.effects[effect][1:3])
            effects.append({"effect_id": effect, "sequence": seq, "artifact_id": artifact,
                            "status": "disputed" if fault else "authorized", "fault_sequence": fault})
        disputed = any(row["fault_sequence"] is not None for row in effects)
        return {"status": "disputed" if disputed else "ok", "events": count, "effects": effects}


def audit_snapshot(db):
    """Replay and reconcile a caller's open read transaction."""
    _require(db.in_transaction, "snapshot requires an open transaction")
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    required = {"controller_metadata", "escrow_metadata", "history_metadata", "authority_events",
                "jobs", "workers", "exposures", "escrow_epoch_faults", "escrow_sources",
                "escrow_artifacts", "effects", "escrow_effects"}
    _require(required <= tables, "incomplete temporal ledger")
    try:
        verify_layout(db)
    except ValueError as error:
        raise AuditError(str(error)) from error
    _match(db, "controller_metadata", "singleton,schema_version,policy_mode", [(1, 2, "cohort")])
    _match(db, "escrow_metadata", "singleton,schema_version", [(1, 1)])
    metadata = db.execute(
        "SELECT singleton,schema_version,last_sequence FROM history_metadata"
    ).fetchall()
    _require(len(metadata) == 1 and metadata[0][:2] == (1, 1)
             and type(metadata[0][2]) is int, "unsupported history metadata")
    replay = _Replay(db)
    count = 0
    for seq, kind, raw in db.execute("SELECT sequence,kind,data FROM authority_events ORDER BY sequence"):
        count += 1
        _require(type(seq) is int and seq == count, "non-contiguous history sequence")
        try:
            replay.apply(seq, kind, _decode(kind, raw))
        except (ValueError, OverflowError, RecursionError) as error:
            raise AuditError(f"event {seq}: {error}") from error
    _require(count == metadata[0][2], "history length mismatch")
    replay.reconcile()
    return replay.results(count)


def audit(path):
    """Check a single read-only SQLite snapshot, raising AuditError on inconsistency.

    checked_at is a recorded decision clock sample. Sequence determines order.
    Neither value proves when a commit was acknowledged to a caller.
    """
    try:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            return audit_snapshot(db)
    except (sqlite3.Error, OSError) as error:
        raise AuditError(f"cannot read temporal ledger: {error}") from error


def main(argv=None):
    """Return 0 for verified history, 1 for invalid data, 2 for disputed effects."""
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    try:
        result = audit(parser.parse_args(argv).ledger)
    except AuditError as error:
        print(json.dumps({"status": "invalid", "reason": str(error)}))
        return 1
    print(json.dumps(result, indent=2))
    return 2 if result["status"] == "disputed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
