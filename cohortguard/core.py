"""A bounded, transactional report-release experiment.

This module is a reference monitor for a local SQLite report store. It does
not isolate worker processes or establish that observed reads are complete.
The caller must enforce those boundaries. The cohort and taint policies are
equivalent reference algorithms, not a demonstrated novel defense.
"""

from __future__ import annotations

from contextlib import contextmanager
import math
import os
import sqlite3
import time
from typing import Callable, Iterator


_MAX_SQLITE_INTEGER = (1 << 63) - 1
_MODES = frozenset({"unrestricted", "job_scope", "cohort", "taint_baseline"})
_REQUIRED_TABLES = frozenset({
    "controller_metadata", "jobs", "workers", "exposures", "effects"
})


def _identifier(value: object, name: str, maximum: int = 255) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    if not value or len(value) > maximum or value.strip() != value:
        raise ValueError(f"{name} must be nonempty, bounded, and unpadded")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{name} contains a control character")
    return value


def _integer(value: object, name: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer, not bool")
    if not minimum <= value <= _MAX_SQLITE_INTEGER:
        raise ValueError(f"{name} is outside the supported integer range")
    return value


def _finite_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a finite number, not bool")
    try:
        converted = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} must be finite") from error
    if not math.isfinite(converted):
        raise ValueError(f"{name} must be finite")
    return converted


class ReleaseController:
    """Durable controller; all state-changing decisions use BEGIN IMMEDIATE.

    Job registrations are immutable. A worker epoch represents a caller-
    attested clean process start; this class cannot verify that attestation.
    Every read in an epoch accumulates permanently, including completed jobs.

    The report store is the ``effects`` table. Authorization, byte charging,
    count charging, and insertion into that store commit atomically. This
    guarantee does not extend to an external network service.

    Each ledger is permanently bound to one policy mode and schema version.
    Unversioned ledgers are rejected; this research prototype has no migration
    mechanism. Baseline comparisons must use separate ledgers.
    """

    _schema_version = 1
    _allow_direct_release = True

    def __init__(
        self,
        db_path: str | os.PathLike[str],
        mode: str = "cohort",
        clock: Callable[[], float] = time.time,
    ) -> None:
        if mode not in _MODES:
            raise ValueError(f"mode must be one of {sorted(_MODES)}")
        if not callable(clock):
            raise TypeError("clock must be callable")
        path = os.fspath(db_path)
        if not isinstance(path, str) or not path or path == ":memory:":
            raise ValueError("db_path must name a persistent file")
        if "\x00" in path:
            raise ValueError("db_path contains a NUL")
        self.db_path = os.path.abspath(path)
        self._mode = mode
        self.clock = clock
        with self._transaction() as connection:
            existing_tables = {
                row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name NOT GLOB 'sqlite_*'"
                )
            }
            if existing_tables:
                if "controller_metadata" not in existing_tables:
                    raise ValueError("unversioned ledger rejected; migrations are unsupported")
                if not _REQUIRED_TABLES.issubset(existing_tables):
                    raise ValueError("incomplete ledger schema rejected")
                metadata = connection.execute(
                    "SELECT singleton, schema_version, policy_mode FROM controller_metadata"
                ).fetchall()
                if len(metadata) != 1 or metadata[0]["singleton"] != 1:
                    raise ValueError("invalid ledger metadata")
                if metadata[0]["schema_version"] != self._schema_version:
                    raise ValueError("unsupported ledger schema version")
                if self._schema_version == 1 and existing_tables & {"history_metadata", "authority_events"}:
                    raise ValueError("history requires a dedicated temporal ledger")
                if metadata[0]["policy_mode"] != mode:
                    raise ValueError("ledger policy mode does not match requested mode")
                self._initialize_extensions(connection, existing_tables)
                return
            statements = (
                """CREATE TABLE controller_metadata (
                    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                    schema_version INTEGER NOT NULL,
                    policy_mode TEXT NOT NULL
                )""",
                """CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    tenant TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    byte_budget INTEGER NOT NULL CHECK(byte_budget >= 0),
                    max_releases INTEGER NOT NULL CHECK(max_releases >= 0),
                    expires_at REAL,
                    revoked INTEGER NOT NULL DEFAULT 0 CHECK(revoked IN (0,1)),
                    bytes_used INTEGER NOT NULL DEFAULT 0 CHECK(bytes_used >= 0),
                    releases_used INTEGER NOT NULL DEFAULT 0 CHECK(releases_used >= 0)
                )""",
                """CREATE TABLE IF NOT EXISTS workers (
                    worker_id TEXT PRIMARY KEY,
                    epoch INTEGER NOT NULL CHECK(epoch > 0),
                    active INTEGER NOT NULL CHECK(active IN (0,1)),
                    unknown INTEGER NOT NULL DEFAULT 0 CHECK(unknown IN (0,1))
                )""",
                """CREATE TABLE IF NOT EXISTS exposures (
                    worker_id TEXT NOT NULL,
                    epoch INTEGER NOT NULL,
                    source_job_id TEXT NOT NULL REFERENCES jobs(job_id),
                    PRIMARY KEY(worker_id, epoch, source_job_id)
                )""",
                """CREATE TABLE IF NOT EXISTS effects (
                    effect_id TEXT PRIMARY KEY,
                    worker_id TEXT NOT NULL,
                    epoch INTEGER NOT NULL,
                    job_id TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    payload BLOB NOT NULL,
                    created_at REAL NOT NULL,
                    mode TEXT NOT NULL
                )""",
            )
            for statement in statements:
                connection.execute(statement)
            connection.execute(
                """INSERT INTO controller_metadata(singleton, schema_version, policy_mode)
                   VALUES (1, ?, ?)""",
                (self._schema_version, mode),
            )
            self._initialize_extensions(connection, existing_tables)

    def _initialize_extensions(self, connection: sqlite3.Connection, tables: set[str]) -> None:
        """Create or verify extensions in the same transaction as core metadata."""

    def _record(self, connection: sqlite3.Connection, kind: str, **data) -> int | None:
        """The version 1 controller keeps no ordered history."""
        return None

    @property
    def mode(self) -> str:
        """The ledger's immutable policy mode."""
        return self._mode

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.db_path, timeout=20, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _now(self) -> float:
        return _finite_number(self.clock(), "clock result")

    @staticmethod
    def _decision(allowed: bool, reason: str) -> dict:
        return {"allowed": allowed, "reason": reason}

    @staticmethod
    def _worker(
        connection: sqlite3.Connection, worker_id: str, epoch: int
    ) -> tuple[sqlite3.Row | None, str | None]:
        row = connection.execute(
            "SELECT * FROM workers WHERE worker_id = ?", (worker_id,)
        ).fetchone()
        if row is None:
            return None, "unknown_worker"
        if row["epoch"] != epoch:
            return row, "stale_epoch"
        if not row["active"]:
            return row, "inactive_worker"
        return row, None

    def register_job(
        self,
        job_id: str,
        tenant: str,
        destination: str,
        byte_budget: int = 100000,
        max_releases: int = 10,
        expires_at: float | None = None,
    ) -> None:
        job_id = _identifier(job_id, "job_id")
        tenant = _identifier(tenant, "tenant")
        destination = _identifier(destination, "destination", 2048)
        byte_budget = _integer(byte_budget, "byte_budget")
        max_releases = _integer(max_releases, "max_releases")
        if expires_at is not None:
            expires_at = _finite_number(expires_at, "expires_at")
        with self._transaction() as connection:
            if connection.execute(
                "SELECT 1 FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone():
                raise ValueError("job_id already exists; grants are immutable")
            connection.execute(
                """INSERT INTO jobs
                   (job_id, tenant, destination, byte_budget, max_releases, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (job_id, tenant, destination, byte_budget, max_releases, expires_at),
            )
            self._record(connection, "register", job_id=job_id, tenant=tenant,
                         destination=destination, byte_budget=byte_budget,
                         max_releases=max_releases, expires_at=expires_at)

    def start_worker(self, worker_id: str) -> int:
        worker_id = _identifier(worker_id, "worker_id")
        with self._transaction() as connection:
            current = connection.execute(
                "SELECT epoch FROM workers WHERE worker_id = ?", (worker_id,)
            ).fetchone()
            epoch = 1 if current is None else current["epoch"] + 1
            _integer(epoch, "epoch", 1)
            connection.execute(
                """INSERT INTO workers(worker_id, epoch, active, unknown)
                   VALUES (?, ?, 1, 0)
                   ON CONFLICT(worker_id) DO UPDATE
                   SET epoch=excluded.epoch, active=1, unknown=0""",
                (worker_id, epoch),
            )
            self._record(connection, "start", worker_id=worker_id, epoch=epoch)
            return epoch

    def observe_read(self, worker_id: str, epoch: int, job_id: str) -> dict:
        worker_id = _identifier(worker_id, "worker_id")
        epoch = _integer(epoch, "epoch", 1)
        job_id = _identifier(job_id, "job_id")
        with self._transaction() as connection:
            _, error = self._worker(connection, worker_id, epoch)
            if error:
                return self._decision(False, error)
            job = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if job is None:
                return self._decision(False, "unknown_job")
            if job["revoked"]:
                return self._decision(False, "job_revoked")
            now = self._now()
            if job["expires_at"] is not None and now >= job["expires_at"]:
                return self._decision(False, "job_expired")
            connection.execute(
                """INSERT OR IGNORE INTO exposures(worker_id, epoch, source_job_id)
                   VALUES (?, ?, ?)""",
                (worker_id, epoch, job_id),
            )
            self._record(connection, "read", worker_id=worker_id, epoch=epoch,
                         job_id=job_id, checked_at=now)
            return self._decision(True, "read_recorded")

    def mark_unknown(self, worker_id: str, epoch: int) -> dict:
        return self._worker_update(worker_id, epoch, "unknown")

    def retire_worker(self, worker_id: str, epoch: int) -> dict:
        return self._worker_update(worker_id, epoch, "retire")

    def _worker_update(self, worker_id: str, epoch: int, operation: str) -> dict:
        worker_id = _identifier(worker_id, "worker_id")
        epoch = _integer(epoch, "epoch", 1)
        with self._transaction() as connection:
            _, error = self._worker(connection, worker_id, epoch)
            if error:
                return self._decision(False, error)
            if operation == "unknown":
                connection.execute(
                    "UPDATE workers SET unknown=1 WHERE worker_id=?", (worker_id,)
                )
                return self._decision(True, "unknown_recorded")
            connection.execute(
                "UPDATE workers SET active=0 WHERE worker_id=?", (worker_id,)
            )
            self._record(connection, "retire", worker_id=worker_id, epoch=epoch)
            return self._decision(True, "worker_retired")

    def revoke_job(self, job_id: str) -> dict:
        job_id = _identifier(job_id, "job_id")
        with self._transaction() as connection:
            result = connection.execute(
                "UPDATE jobs SET revoked=1 WHERE job_id=? AND revoked=0", (job_id,)
            )
            if result.rowcount:
                self._record(connection, "revoke", job_id=job_id)
            elif connection.execute(
                "SELECT 1 FROM jobs WHERE job_id=?", (job_id,)
            ).fetchone() is None:
                return self._decision(False, "unknown_job")
            return self._decision(True, "job_revoked")

    @staticmethod
    def _cohort_sources(
        connection: sqlite3.Connection,
        worker_id: str,
        epoch: int,
        job_id: str,
        destination: str,
        now: float,
    ) -> tuple[list[sqlite3.Row], str | None]:
        # Algorithm 1: enumerate every source that could contribute bytes.
        sources = connection.execute(
            """SELECT jobs.* FROM exposures JOIN jobs
               ON jobs.job_id=exposures.source_job_id
               WHERE worker_id=? AND epoch=? ORDER BY jobs.job_id""",
            (worker_id, epoch),
        ).fetchall()
        if not any(source["job_id"] == job_id for source in sources):
            return [], "claimed_job_not_observed"
        for source in sources:
            if source["revoked"]:
                return [], "source_revoked"
            if source["expires_at"] is not None and now >= source["expires_at"]:
                return [], "source_expired"
            if source["destination"] != destination:
                return [], "source_destination_mismatch"
        return sources, None

    @staticmethod
    def _taint_sources(
        connection: sqlite3.Connection,
        worker_id: str,
        epoch: int,
        job_id: str,
        destination: str,
        now: float,
    ) -> tuple[list[sqlite3.Row], str | None]:
        # Algorithm 2: conventional accumulated labels with permission meet.
        # This intentionally does not call the cohort algorithm.
        labels = {
            row[0]
            for row in connection.execute(
                "SELECT source_job_id FROM exposures WHERE worker_id=? AND epoch=?",
                (worker_id, epoch),
            )
        }
        if job_id not in labels:
            return [], "claimed_job_not_observed"
        sources = [
            connection.execute("SELECT * FROM jobs WHERE job_id=?", (label,)).fetchone()
            for label in sorted(labels)
        ]
        grants = [frozenset({source["destination"]}) for source in sources]
        permitted = frozenset.intersection(*grants)
        invalid = {
            source["job_id"]: (
                "source_revoked" if source["revoked"] else
                "source_expired" if source["expires_at"] is not None
                and now >= source["expires_at"] else
                "source_destination_mismatch" if source["destination"] != destination
                else None
            )
            for source in sources
        }
        for label in sorted(labels):
            if invalid[label]:
                return [], invalid[label]
        if destination not in permitted:
            return [], "source_destination_mismatch"
        return sources, None

    def release(
        self,
        worker_id: str,
        epoch: int,
        job_id: str,
        destination: str,
        payload: bytes,
        effect_id: str,
    ) -> dict:
        if not self._allow_direct_release:
            raise ValueError("direct release disabled on history ledgers, use commit_artifact")
        worker_id = _identifier(worker_id, "worker_id")
        epoch = _integer(epoch, "epoch", 1)
        job_id = _identifier(job_id, "job_id")
        destination = _identifier(destination, "destination", 2048)
        effect_id = _identifier(effect_id, "effect_id")
        if not isinstance(payload, bytes):
            raise TypeError("payload must be bytes")

        def result(allowed: bool, reason: str, replayed: bool = False) -> dict:
            return {
                "allowed": allowed,
                "reason": reason,
                "replayed": replayed,
                "effect_id": effect_id,
            }

        with self._transaction() as connection:
            worker, error = self._worker(connection, worker_id, epoch)
            if error:
                return result(False, error)
            previous = connection.execute(
                "SELECT * FROM effects WHERE effect_id=?", (effect_id,)
            ).fetchone()
            if previous is not None:
                binding = (worker_id, epoch, job_id, destination, payload)
                old_binding = tuple(previous[key] for key in (
                    "worker_id", "epoch", "job_id", "destination", "payload"
                ))
                if binding != old_binding:
                    return result(False, "idempotency_conflict")
                # This is a historical fact, not a newly authorized release.
                return result(True, "already_committed", replayed=True)

            now = self._now()
            source_jobs: list[sqlite3.Row] = []
            if self.mode != "unrestricted":
                claimed = connection.execute(
                    "SELECT * FROM jobs WHERE job_id=?", (job_id,)
                ).fetchone()
                if claimed is None:
                    return result(False, "unknown_job")
                if claimed["revoked"]:
                    return result(False, "job_revoked")
                if claimed["expires_at"] is not None and now >= claimed["expires_at"]:
                    return result(False, "job_expired")
                if claimed["destination"] != destination:
                    return result(False, "job_destination_mismatch")
                if claimed["releases_used"] >= claimed["max_releases"]:
                    return result(False, "release_limit")
                if self.mode == "job_scope":
                    source_jobs = [claimed]
                else:
                    if worker["unknown"]:
                        return result(False, "unknown_exposure")
                    policy = (
                        self._cohort_sources if self.mode == "cohort"
                        else self._taint_sources
                    )
                    source_jobs, error = policy(
                        connection, worker_id, epoch, job_id, destination, now
                    )
                    if error:
                        return result(False, error)
                if any(
                    len(payload) > source["byte_budget"] - source["bytes_used"]
                    for source in source_jobs
                ):
                    return result(False, "byte_budget")

                connection.execute(
                    "UPDATE jobs SET releases_used=releases_used+1 WHERE job_id=?",
                    (job_id,),
                )
                for source in source_jobs:
                    connection.execute(
                        "UPDATE jobs SET bytes_used=bytes_used+? WHERE job_id=?",
                        (len(payload), source["job_id"]),
                    )

            connection.execute(
                """INSERT INTO effects
                   (effect_id, worker_id, epoch, job_id, destination, payload, created_at, mode)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (effect_id, worker_id, epoch, job_id, destination, payload, now, self.mode),
            )
            return result(True, "committed")
