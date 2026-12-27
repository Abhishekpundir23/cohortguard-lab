"""Private, immutable report fragments with capture-time conservative provenance.

This is a coordinator-only API, not an endpoint exposed to workers. The caller
must record every input before delivering it and must attest a genuinely clean
process when starting an epoch. Payloads are copied into trusted SQLite storage;
workers never supply or narrow provenance. A later read cannot change bytes
already captured, so its label is not retroactively attached to that artifact.

Capture is not release and does not confer current permission. Every actual
report-store insert revalidates the artifact's entire source set, in the same
transaction as quota charging and insertion. No external-delivery or report
correctness guarantee is made. These are ordinary provenance/escrow mechanisms,
not a claim of a novel security primitive.
"""

from __future__ import annotations

import os
import sqlite3
import time
from typing import Callable

from .core import ReleaseController, _identifier, _integer


_ESCROW_VERSION = 1
_MAX_ARTIFACT_BYTES = 65536
_ESCROW_TABLES = frozenset({
    "escrow_metadata", "escrow_artifacts", "escrow_sources", "escrow_effects",
    "escrow_epoch_faults"
})


class EscrowController(ReleaseController):
    """Explicit extension of a cohort ledger with versioned private escrow.

    The original core schema remains version 1. Opening this class explicitly
    adds the separately versioned escrow schema to a valid cohort ledger;
    partial, unversioned or unsupported escrow schemas fail closed. Other core
    policy modes are not accepted. Escrow and ordinary releases share quotas.

    Retiring a worker closes its right to capture more artifacts, but does not
    erase artifacts already copied to the trusted store. The API cannot prove
    that the host, input broker, or clean-process attestation is trustworthy.
    After enabling escrow, use this controller for every mutation: a base-only
    monitor cannot preserve historical escrow fault records across replacement.
    """

    def __init__(
        self,
        db_path: str | os.PathLike[str],
        mode: str = "cohort",
        clock: Callable[[], float] = time.time,
    ) -> None:
        if mode != "cohort":
            raise ValueError("escrow requires cohort policy mode")
        super().__init__(db_path, mode=mode, clock=clock)

    def _initialize_extensions(self, connection: sqlite3.Connection, tables: set[str]) -> None:
        existing = tables & _ESCROW_TABLES
        if existing:
            if existing != _ESCROW_TABLES:
                raise ValueError("incomplete or unversioned escrow schema")
            rows = connection.execute(
                "SELECT singleton, schema_version FROM escrow_metadata"
            ).fetchall()
            if (len(rows) != 1 or rows[0]["singleton"] != 1
                    or rows[0]["schema_version"] != _ESCROW_VERSION):
                raise ValueError("unsupported or invalid escrow schema version")
            return
        for statement in (
            """CREATE TABLE escrow_metadata (
                singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                schema_version INTEGER NOT NULL
            )""",
            """CREATE TABLE escrow_artifacts (
                artifact_id TEXT PRIMARY KEY,
                worker_id TEXT NOT NULL,
                epoch INTEGER NOT NULL CHECK(epoch > 0),
                job_id TEXT NOT NULL REFERENCES jobs(job_id),
                payload BLOB NOT NULL CHECK(length(payload) <= 65536),
                source_count INTEGER NOT NULL CHECK(source_count > 0),
                captured_at REAL NOT NULL
            )""",
            """CREATE TABLE escrow_sources (
                artifact_id TEXT NOT NULL REFERENCES escrow_artifacts(artifact_id),
                source_job_id TEXT NOT NULL REFERENCES jobs(job_id),
                PRIMARY KEY(artifact_id, source_job_id)
            )""",
            """CREATE TABLE escrow_effects (
                effect_id TEXT PRIMARY KEY REFERENCES effects(effect_id),
                artifact_id TEXT NOT NULL REFERENCES escrow_artifacts(artifact_id)
            )""",
            """CREATE TABLE escrow_epoch_faults (
                worker_id TEXT NOT NULL,
                epoch INTEGER NOT NULL,
                PRIMARY KEY(worker_id, epoch)
            )""",
        ):
            connection.execute(statement)
        connection.execute(
            "INSERT INTO escrow_metadata VALUES (1, ?)", (_ESCROW_VERSION,)
        )

    def mark_unknown(self, worker_id: str, epoch: int) -> dict:
        """Persist a provenance fault for all pending captures from this epoch.

        A tracking fault may have begun before it was noticed. Unlike a later
        ordinary recorded read, it invalidates the completeness proof of every
        pending artifact from that epoch, even after worker replacement. This
        operation accepts an old epoch with recorded exposure/artifacts so that
        a delayed fault report cannot be defeated by retirement or replacement.
        """
        worker_id = _identifier(worker_id, "worker_id")
        epoch = _integer(epoch, "epoch", 1)
        with self._transaction() as connection:
            current = connection.execute(
                "SELECT epoch FROM workers WHERE worker_id=?", (worker_id,)
            ).fetchone()
            historical = connection.execute(
                "SELECT 1 FROM exposures WHERE worker_id=? AND epoch=? UNION ALL "
                "SELECT 1 FROM escrow_artifacts WHERE worker_id=? AND epoch=? LIMIT 1",
                (worker_id, epoch, worker_id, epoch),
            ).fetchone()
            if current is None or (current["epoch"] != epoch and historical is None):
                return self._decision(False, "unknown_epoch")
            connection.execute(
                "UPDATE workers SET unknown=1 WHERE worker_id=? AND epoch=?", (worker_id, epoch)
            )
            fault = connection.execute(
                "INSERT OR IGNORE INTO escrow_epoch_faults VALUES (?, ?)", (worker_id, epoch)
            )
            if fault.rowcount:
                self._record(connection, "fault", worker_id=worker_id, epoch=epoch)
            return self._decision(True, "unknown_recorded")

    def capture_artifact(
        self,
        worker_id: str,
        epoch: int,
        job_id: str,
        payload: bytes,
        artifact_id: str,
    ) -> dict:
        """Copy a bounded output and all observed origins into private escrow.

        Source revocation may race with output receipt. Capture can retain such
        bytes privately; it never releases them. Commit checks current authority.
        An exact capture retry returns the original capture, including its old
        source set; it does not recapture new bytes with a narrower label.
        """
        worker_id = _identifier(worker_id, "worker_id")
        epoch = _integer(epoch, "epoch", 1)
        job_id = _identifier(job_id, "job_id")
        artifact_id = _identifier(artifact_id, "artifact_id")
        if not isinstance(payload, bytes):
            raise TypeError("payload must be bytes")
        if len(payload) > _MAX_ARTIFACT_BYTES:
            raise ValueError("artifact payload exceeds 65536 bytes")

        def result(allowed: bool, reason: str, replayed: bool = False) -> dict:
            return {"allowed": allowed, "reason": reason,
                    "artifact_id": artifact_id, "replayed": replayed}

        with self._transaction() as connection:
            worker, error = self._worker(connection, worker_id, epoch)
            if error:
                return result(False, error)
            if worker["unknown"]:
                return result(False, "unknown_exposure")
            previous = connection.execute(
                "SELECT * FROM escrow_artifacts WHERE artifact_id=?", (artifact_id,)
            ).fetchone()
            if previous is not None:
                binding = (worker_id, epoch, job_id, payload)
                old_binding = tuple(previous[key] for key in (
                    "worker_id", "epoch", "job_id", "payload"
                ))
                if binding != old_binding:
                    return result(False, "artifact_conflict")
                return result(True, "already_captured", replayed=True)
            sources = [
                row[0] for row in connection.execute(
                    "SELECT source_job_id FROM exposures WHERE worker_id=? "
                    "AND epoch=? ORDER BY source_job_id", (worker_id, epoch)
                )
            ]
            if job_id not in sources:
                return result(False, "claimed_job_not_observed")
            captured_at = self._now()
            connection.execute(
                """INSERT INTO escrow_artifacts
                   (artifact_id, worker_id, epoch, job_id, payload, source_count, captured_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (artifact_id, worker_id, epoch, job_id, payload, len(sources), captured_at),
            )
            connection.executemany(
                "INSERT INTO escrow_sources VALUES (?, ?)",
                ((artifact_id, source) for source in sources),
            )
            self._record(connection, "capture", artifact_id=artifact_id, worker_id=worker_id,
                         epoch=epoch, job_id=job_id, payload=payload, captured_at=captured_at)
            return result(True, "captured")

    @staticmethod
    def _artifact_authority(
        connection: sqlite3.Connection,
        artifact: sqlite3.Row,
        destination: str,
        now: float,
    ) -> tuple[list[sqlite3.Row], str | None]:
        if connection.execute(
            "SELECT 1 FROM escrow_epoch_faults WHERE worker_id=? AND epoch=?",
            (artifact["worker_id"], artifact["epoch"]),
        ).fetchone():
            return [], "unknown_exposure"
        if connection.execute(
            "SELECT 1 FROM workers WHERE worker_id=? AND epoch=? AND unknown=1",
            (artifact["worker_id"], artifact["epoch"]),
        ).fetchone():
            return [], "unknown_exposure"
        sources = connection.execute(
            """SELECT jobs.* FROM escrow_sources JOIN jobs
               ON jobs.job_id=escrow_sources.source_job_id
               WHERE artifact_id=? ORDER BY jobs.job_id""",
            (artifact["artifact_id"],),
        ).fetchall()
        if len(sources) != artifact["source_count"]:
            return [], "incomplete_provenance"
        claimed = next((source for source in sources
                        if source["job_id"] == artifact["job_id"]), None)
        if claimed is None:
            return [], "incomplete_provenance"
        for source in sources:
            if source["revoked"]:
                return [], "source_revoked"
            if source["expires_at"] is not None and now >= source["expires_at"]:
                return [], "source_expired"
            if source["destination"] != destination:
                return [], "source_destination_mismatch"
        if claimed["releases_used"] >= claimed["max_releases"]:
            return [], "release_limit"
        if any(len(artifact["payload"]) > source["byte_budget"] - source["bytes_used"]
               for source in sources):
            return [], "byte_budget"
        return sources, None

    def artifact_eligibility(self, artifact_id: str, destination: str) -> dict:
        """Advisory snapshot only; commit_artifact always repeats the checks."""
        artifact_id = _identifier(artifact_id, "artifact_id")
        destination = _identifier(destination, "destination", 2048)
        with self._transaction() as connection:
            artifact = connection.execute(
                "SELECT * FROM escrow_artifacts WHERE artifact_id=?", (artifact_id,)
            ).fetchone()
            if artifact is None:
                return self._decision(False, "unknown_artifact")
            _, error = self._artifact_authority(connection, artifact, destination, self._now())
            return self._decision(error is None, error or "eligible_snapshot")

    def inspect_artifact(self, artifact_id: str) -> dict | None:
        """Read private bytes/metadata for trusted coordinator code only."""
        artifact_id = _identifier(artifact_id, "artifact_id")
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT * FROM escrow_artifacts WHERE artifact_id=?", (artifact_id,)
            ).fetchone()
            if row is None:
                return None
            artifact = dict(row)
            artifact["source_job_ids"] = tuple(
                source[0] for source in connection.execute(
                    "SELECT source_job_id FROM escrow_sources WHERE artifact_id=? "
                    "ORDER BY source_job_id", (artifact_id,)
                )
            )
            return artifact

    def _original_sequence(self, connection: sqlite3.Connection, effect: sqlite3.Row) -> int | None:
        """Version 1 has no sequence identifiers."""
        return None

    def commit_artifact(self, artifact_id: str, destination: str, effect_id: str) -> dict:
        """Revalidate captured origins and atomically commit the actual report.

        The artifact's originating epoch need not still be active: these are
        immutable bytes previously copied out, not permission for the retired
        worker to emit anything new. Exact retries report an existing effect
        without reauthorization or charging; they never create a new effect.
        """
        artifact_id = _identifier(artifact_id, "artifact_id")
        destination = _identifier(destination, "destination", 2048)
        effect_id = _identifier(effect_id, "effect_id")

        def result(allowed: bool, reason: str, replayed: bool = False,
                   sequence: int | None = None) -> dict:
            decision = {"allowed": allowed, "reason": reason,
                        "effect_id": effect_id, "replayed": replayed}
            if sequence is not None:
                decision["sequence"] = sequence
            return decision

        with self._transaction() as connection:
            artifact = connection.execute(
                "SELECT * FROM escrow_artifacts WHERE artifact_id=?", (artifact_id,)
            ).fetchone()
            if artifact is None:
                return result(False, "unknown_artifact")
            previous = connection.execute(
                "SELECT effects.*, escrow_effects.artifact_id FROM effects "
                "LEFT JOIN escrow_effects USING(effect_id) WHERE effect_id=?", (effect_id,)
            ).fetchone()
            if previous is not None:
                binding = (artifact_id, destination, artifact["worker_id"],
                           artifact["epoch"], artifact["job_id"], artifact["payload"])
                old_binding = tuple(previous[key] for key in (
                    "artifact_id", "destination", "worker_id", "epoch", "job_id", "payload"
                ))
                if binding != old_binding:
                    return result(False, "idempotency_conflict")
                return result(True, "already_committed", replayed=True,
                              sequence=self._original_sequence(connection, previous))
            now = self._now()
            sources, error = self._artifact_authority(connection, artifact, destination, now)
            if error:
                return result(False, error)
            connection.execute(
                "UPDATE jobs SET releases_used=releases_used+1 WHERE job_id=?",
                (artifact["job_id"],),
            )
            for source in sources:
                connection.execute(
                    "UPDATE jobs SET bytes_used=bytes_used+? WHERE job_id=?",
                    (len(artifact["payload"]), source["job_id"]),
                )
            connection.execute(
                """INSERT INTO effects
                   (effect_id, worker_id, epoch, job_id, destination, payload, created_at, mode)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (effect_id, artifact["worker_id"], artifact["epoch"], artifact["job_id"],
                 destination, artifact["payload"], now, self.mode),
            )
            connection.execute("INSERT INTO escrow_effects VALUES (?, ?)", (effect_id, artifact_id))
            sequence = self._record(connection, "commit", artifact_id=artifact_id,
                                    effect_id=effect_id, destination=destination, checked_at=now)
            return result(True, "committed", sequence=sequence)
