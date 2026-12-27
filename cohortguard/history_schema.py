"""Storage format shared by the independent reader and the temporal writer."""

HISTORY_SCHEMA = {
    "history_metadata": """CREATE TABLE history_metadata (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        schema_version INTEGER NOT NULL,
        last_sequence INTEGER NOT NULL CHECK(last_sequence >= 0)
    )""",
    "authority_events": """CREATE TABLE authority_events (
        sequence INTEGER PRIMARY KEY CHECK(sequence > 0),
        kind TEXT NOT NULL,
        data TEXT NOT NULL
    )""",
    "original_commit": """CREATE UNIQUE INDEX original_commit
        ON authority_events(json_extract(data, '$.effect_id')) WHERE kind='commit'""",
}


def verify_layout(connection):
    """Reject a partially installed or different version of the history format."""
    for name, statement in HISTORY_SCHEMA.items():
        row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE name=? AND type IN ('table','index')",
            (name,),
        ).fetchone()
        if not row or not row[0] or row[0].split() != statement.split():
            label = "commit index" if name == "original_commit" else name
            raise ValueError(f"invalid history schema for {label}")
