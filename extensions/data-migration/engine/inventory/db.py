"""Derived SQLite index for the inventory store (stdlib ``sqlite3``).

The DB is a *derived, regenerable* read index — never the source of truth (the
git-tracked ``inventory.jsonl`` is). This module owns the versioned schema and its
forward-migration ladder:

* :func:`open_db` opens (creating if absent) a DB at a **pre-resolved** path and
  migrates it forward to :data:`CURRENT_SCHEMA_VERSION`;
* :func:`migrate` runs the ordered forward-migration steps keyed on
  ``PRAGMA user_version``, idempotently, wrapping any failure as
  ``SCHEMA_MIGRATION_FAILED`` naming the from/to version;
* :func:`record_source_hash` / :func:`read_source_hash` round-trip the JSONL content
  hash recorded on the DB (the freshness key);
* :func:`write_records` / :func:`read_records` fully replace / reconstruct the entity
  set, storing ``metadata`` as a JSON column and ``upstreams`` as indexed ``edges``.

No vendor concept appears in the schema (Principle 3); ``entity_type`` is a generic
string column, not a source-system enum.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Callable, Dict, List, Optional

from .errors import SCHEMA_MIGRATION_FAILED, StoreError
from .record import StoreRecord

CURRENT_SCHEMA_VERSION = 1

_SOURCE_HASH_KEY = "source_hash"


def _migrate_to_v1(conn: sqlite3.Connection) -> None:
    """Create the v1 schema: entities, indexed edges, and a meta key/value table."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS entities (
            id          TEXT PRIMARY KEY,
            entity_type TEXT NOT NULL,
            metadata    TEXT NOT NULL DEFAULT '{}'
        );
        CREATE TABLE IF NOT EXISTS edges (
            from_id TEXT NOT NULL,
            to_id   TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_edges_from ON edges(from_id);
        CREATE TABLE IF NOT EXISTS meta (
            key   TEXT PRIMARY KEY,
            value TEXT
        );
        """
    )


# Ordered forward-migration ladder. Index i upgrades user_version i -> i+1.
_MIGRATIONS: List[Callable[[sqlite3.Connection], None]] = [
    _migrate_to_v1,
]


def migrate(conn: sqlite3.Connection) -> None:
    """Apply forward migrations until ``user_version`` reaches the current version.

    Idempotent: a DB already at the current version is left unchanged. Any failure is
    wrapped as ``SCHEMA_MIGRATION_FAILED`` naming the from/to version.
    """
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    while version < CURRENT_SCHEMA_VERSION:
        step = _MIGRATIONS[version]
        target = version + 1
        try:
            step(conn)
            conn.execute(f"PRAGMA user_version = {target}")
            conn.commit()
        except Exception:
            conn.rollback()
            raise StoreError(
                SCHEMA_MIGRATION_FAILED, f"{version}->{target}"
            ) from None
        version = target


def open_db(resolved_path) -> sqlite3.Connection:
    """Open (creating if absent) a DB at a pre-resolved path, migrated forward.

    Path containment is the store's responsibility (Task 6); this accepts an
    already-validated path.
    """
    conn = sqlite3.connect(str(resolved_path))
    migrate(conn)
    return conn


def record_source_hash(conn: sqlite3.Connection, source_hash: str) -> None:
    """Record the JSONL content hash this DB was imported from."""
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (_SOURCE_HASH_KEY, source_hash),
    )
    conn.commit()


def read_source_hash(conn: sqlite3.Connection) -> Optional[str]:
    """Return the recorded source hash, or ``None`` if the DB has never been imported."""
    row = conn.execute(
        "SELECT value FROM meta WHERE key = ?", (_SOURCE_HASH_KEY,)
    ).fetchone()
    return row[0] if row else None


def write_records(conn: sqlite3.Connection, records: List[StoreRecord]) -> None:
    """Fully replace the entity + edge set with ``records`` (derived rebuild)."""
    conn.execute("DELETE FROM entities")
    conn.execute("DELETE FROM edges")
    for rec in records:
        conn.execute(
            "INSERT INTO entities(id, entity_type, metadata) VALUES(?, ?, ?)",
            (rec.id, rec.entity_type, json.dumps(rec.metadata, sort_keys=True)),
        )
        for upstream in rec.upstreams:
            conn.execute(
                "INSERT INTO edges(from_id, to_id) VALUES(?, ?)",
                (rec.id, upstream),
            )
    conn.commit()


def read_records(conn: sqlite3.Connection) -> List[StoreRecord]:
    """Reconstruct the entity set as :class:`StoreRecord`s (metadata decoded from JSON)."""
    upstreams: Dict[str, List[str]] = {}
    for from_id, to_id in conn.execute(
        "SELECT from_id, to_id FROM edges ORDER BY rowid"
    ):
        upstreams.setdefault(from_id, []).append(to_id)

    records: List[StoreRecord] = []
    for id_, entity_type, metadata_json in conn.execute(
        "SELECT id, entity_type, metadata FROM entities ORDER BY id"
    ):
        records.append(
            StoreRecord(
                id=id_,
                entity_type=entity_type,
                upstreams=upstreams.get(id_, []),
                metadata=json.loads(metadata_json) if metadata_json else {},
            )
        )
    return records
