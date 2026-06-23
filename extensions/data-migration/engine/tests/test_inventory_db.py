"""Unit tests for the derived SQLite index (Task 4).

Covers: fresh-DB schema creation (``entities`` / indexed ``edges`` / ``meta``) and
``PRAGMA user_version`` set to the current schema version; idempotent forward
migration from an older version; source-hash round-trip; record write/read
reconstructing ``{id, entity_type, upstreams, metadata}`` with metadata stored as JSON.
"""

import sqlite3

from inventory.db import (
    CURRENT_SCHEMA_VERSION,
    open_db,
    migrate,
    record_source_hash,
    read_source_hash,
    write_records,
    read_records,
)
from inventory.record import StoreRecord


def test_fresh_db_creates_schema_and_version(tmp_path):
    db = tmp_path / "inventory.db"
    conn = open_db(db)
    try:
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert {"entities", "edges", "meta"} <= names
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        assert version == CURRENT_SCHEMA_VERSION
        # edges has an index (for upstream lookups).
        idx = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )
        }
        assert any("edges" in name for name in idx)
    finally:
        conn.close()


def test_migrate_is_idempotent(tmp_path):
    db = tmp_path / "inventory.db"
    conn = open_db(db)
    try:
        migrate(conn)  # second run is a no-op
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
    finally:
        conn.close()


def test_migrate_forward_from_version_zero(tmp_path):
    db = tmp_path / "inventory.db"
    # Simulate a pre-schema DB at user_version 0.
    raw = sqlite3.connect(db)
    raw.execute("PRAGMA user_version = 0")
    raw.commit()
    raw.close()

    conn = open_db(db)  # should migrate forward
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert {"entities", "edges", "meta"} <= names
    finally:
        conn.close()


def test_source_hash_round_trip(tmp_path):
    db = tmp_path / "inventory.db"
    conn = open_db(db)
    try:
        assert read_source_hash(conn) is None
        record_source_hash(conn, "deadbeef")
        assert read_source_hash(conn) == "deadbeef"
        record_source_hash(conn, "cafef00d")
        assert read_source_hash(conn) == "cafef00d"
    finally:
        conn.close()


def test_write_then_read_records_round_trip(tmp_path):
    db = tmp_path / "inventory.db"
    conn = open_db(db)
    try:
        recs = [
            StoreRecord(id="t:a", entity_type="t"),
            StoreRecord(
                id="t:b",
                entity_type="t",
                upstreams=["t:a"],
                metadata={"warehouse": "ENV_WAREHOUSE_NAME"},
            ),
        ]
        write_records(conn, recs)
        out = {r.id: r for r in read_records(conn)}
        assert set(out) == {"t:a", "t:b"}
        assert out["t:b"].upstreams == ["t:a"]
        assert out["t:b"].metadata == {"warehouse": "ENV_WAREHOUSE_NAME"}
        assert out["t:a"].metadata == {}
    finally:
        conn.close()


def test_write_records_replaces_prior_set(tmp_path):
    db = tmp_path / "inventory.db"
    conn = open_db(db)
    try:
        write_records(conn, [StoreRecord(id="t:a", entity_type="t")])
        write_records(conn, [StoreRecord(id="t:b", entity_type="t")])
        ids = {r.id for r in read_records(conn)}
        assert ids == {"t:b"}  # full replace, not append
    finally:
        conn.close()
