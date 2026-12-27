"""An opt-in SQLite ledger that orders authority changes and report commits.

The ledger trusts the same broker, clock and local store as EscrowController.
Only successful mutations and authorized input observations have sequence
numbers. Denials and retry attempts belong in a separate caller trace.
"""

import hashlib
import json
import sqlite3

from .escrow import EscrowController, _ESCROW_TABLES
from .history_schema import HISTORY_SCHEMA, verify_layout


class TemporalController(EscrowController):
    """Require a fresh database or an existing, complete version 2 ledger."""

    _schema_version = 2
    _allow_direct_release = False

    def _initialize_extensions(self, connection: sqlite3.Connection, tables: set[str]) -> None:
        required = _ESCROW_TABLES | {"authority_events", "history_metadata"}
        if tables and not required <= tables:
            raise ValueError("incomplete history or escrow schema")
        super()._initialize_extensions(connection, tables)
        if not tables:
            for statement in HISTORY_SCHEMA.values():
                connection.execute(statement)
            connection.execute("INSERT INTO history_metadata VALUES (1,1,0)")
            return

        # This version only supports ledgers initialized by this writer.
        # Never fill holes or synthesize events for a pre-existing ledger.
        verify_layout(connection)
        metadata = connection.execute("SELECT * FROM history_metadata").fetchall()
        count, last = connection.execute(
            "SELECT count(*), coalesce(max(sequence),0) FROM authority_events"
        ).fetchone()
        if len(metadata) != 1 or tuple(metadata[0]) != (1, 1, count) or count != last:
            raise ValueError("unsupported history version or incomplete sequence")

    def _record(self, connection: sqlite3.Connection, kind: str, **data) -> int:
        if kind == "capture":
            # Keep private bytes in escrow. Bind the history to that exact copy.
            data["payload_sha256"] = hashlib.sha256(data.pop("payload")).hexdigest()
        event = connection.execute(
            "INSERT INTO authority_events(kind,data) VALUES (?,?)",
            (kind, json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False)),
        )
        if event.rowcount != 1:
            raise ValueError("history append failed")
        sequence = event.lastrowid
        updated = connection.execute(
            """UPDATE history_metadata SET last_sequence=?
               WHERE singleton=1 AND schema_version=1 AND last_sequence=?""",
            (sequence, sequence - 1),
        )
        if updated.rowcount != 1:
            raise ValueError("history sequence is inconsistent")
        return sequence

    def _original_sequence(self, connection: sqlite3.Connection, effect: sqlite3.Row) -> int:
        event = connection.execute(
            """SELECT sequence, data FROM authority_events
               WHERE kind='commit' AND json_extract(data, '$.effect_id')=?""",
            (effect["effect_id"],),
        ).fetchone()
        if event is None or json.loads(event["data"]) != {
            "effect_id": effect["effect_id"], "artifact_id": effect["artifact_id"],
            "destination": effect["destination"], "checked_at": effect["created_at"],
        }:
            raise ValueError("missing or inconsistent original commit")
        return event["sequence"]
