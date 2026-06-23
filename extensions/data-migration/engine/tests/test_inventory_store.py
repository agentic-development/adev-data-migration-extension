"""Unit tests for the InventoryStore sync facade (Task 5), CLI (Task 7), and the
derived-index .gitignore entries (Task 9).
"""

import json
from pathlib import Path

import pytest

from inventory.store import InventoryStore
from inventory.record import StoreRecord
from inventory.errors import StoreError


REPO_ROOT = Path(__file__).resolve().parents[4]


def _seed_jsonl(store_dir, records):
    """Write a canonical inventory.jsonl directly (simulating committed truth)."""
    from inventory.record import to_canonical_jsonl

    store_dir.mkdir(parents=True, exist_ok=True)
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(records), encoding="utf-8"
    )


def _store(tmp_path):
    return InventoryStore(project_root=tmp_path, store_dir="inventory")


# --- Task 5: facade behaviors ---------------------------------------------


def test_flush_is_byte_identical_on_rerun(tmp_path):
    store = _store(tmp_path)
    recs = [
        StoreRecord(id="t:b", entity_type="t", upstreams=["t:a"]),
        StoreRecord(id="t:a", entity_type="t"),
    ]
    store.write(recs)
    jsonl = tmp_path / "inventory" / "inventory.jsonl"
    first = jsonl.read_bytes()
    store.flush()
    assert jsonl.read_bytes() == first  # deterministic re-serialization


def test_import_is_noop_when_hash_unchanged(tmp_path):
    store_dir = tmp_path / "inventory"
    _seed_jsonl(store_dir, [StoreRecord(id="t:a", entity_type="t")])
    store = _store(tmp_path)
    summary1 = store.import_jsonl()
    assert summary1["imported"] is True
    db = store_dir / "inventory.db"
    mtime1 = db.stat().st_mtime_ns
    summary2 = store.import_jsonl()
    assert summary2["imported"] is False  # no-op fast path
    assert db.stat().st_mtime_ns == mtime1  # DB not rewritten


def test_deleted_db_rebuilt_on_read(tmp_path):
    store_dir = tmp_path / "inventory"
    _seed_jsonl(store_dir, [StoreRecord(id="t:a", entity_type="t")])
    store = _store(tmp_path)
    store.import_jsonl()
    (store_dir / "inventory.db").unlink()
    recs = store.read()
    assert {r.id for r in recs} == {"t:a"}
    assert (store_dir / "inventory.db").exists()  # rebuilt


def test_jsonl_change_auto_imported_on_read(tmp_path):
    store_dir = tmp_path / "inventory"
    _seed_jsonl(store_dir, [StoreRecord(id="t:a", entity_type="t")])
    store = _store(tmp_path)
    store.read()  # establishes DB at the original hash
    # Simulate a merge: rewrite JSONL with a new entity set (changed hash).
    _seed_jsonl(
        store_dir,
        [StoreRecord(id="t:a", entity_type="t"), StoreRecord(id="t:b", entity_type="t")],
    )
    recs = store.read()  # must auto-import
    assert {r.id for r in recs} == {"t:a", "t:b"}


def test_duplicate_id_rejected(tmp_path):
    store_dir = tmp_path / "inventory"
    store_dir.mkdir(parents=True)
    # Write a raw JSONL with a duplicate id (cannot use canonical serializer).
    (store_dir / "inventory.jsonl").write_text(
        '{"id":"t:a","entity_type":"t","upstreams":[],"metadata":{}}\n'
        '{"id":"t:a","entity_type":"t","upstreams":[],"metadata":{}}\n',
        encoding="utf-8",
    )
    store = _store(tmp_path)
    with pytest.raises(StoreError) as e:
        store.import_jsonl()
    assert e.value.code == "DUPLICATE_ENTITY_ID"
    assert "t:a" in str(e.value)


def test_dangling_upstream_counted_not_dropped(tmp_path):
    store_dir = tmp_path / "inventory"
    _seed_jsonl(
        store_dir,
        [StoreRecord(id="t:b", entity_type="t", upstreams=["t:missing"])],
    )
    store = _store(tmp_path)
    summary = store.import_jsonl()
    assert summary["dangling_upstreams"]  # listed
    assert any("t:missing" in d for d in summary["dangling_upstreams"])
    assert summary["dangling_upstream_count"] == 1
    # operation still succeeded (exit-0 condition) — entity retained
    assert {r.id for r in store.read()} == {"t:b"}


def test_dry_run_writes_nothing(tmp_path):
    store_dir = tmp_path / "inventory"
    _seed_jsonl(store_dir, [StoreRecord(id="t:a", entity_type="t")])
    store = InventoryStore(project_root=tmp_path, store_dir="inventory", dry_run=True)
    summary = store.import_jsonl()
    assert summary["dry_run"] is True
    assert not (store_dir / "inventory.db").exists()  # nothing written


# --- Task 9: .gitignore derived-index entries -----------------------------


def test_gitignore_ignores_derived_index():
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "inventory.db" in gitignore
    assert "inventory.db-wal" in gitignore
    assert "inventory.db-shm" in gitignore


# --- Task 7: CLI shim ------------------------------------------------------


def test_cli_import_exits_zero_with_json_summary(tmp_path, capsys):
    from inventory.__main__ import main

    store_dir = tmp_path / "inventory"
    _seed_jsonl(store_dir, [StoreRecord(id="t:a", entity_type="t")])
    rc = main(["import", "--project-root", str(tmp_path), "--store-dir", "inventory"])
    assert rc == 0
    out = capsys.readouterr().out
    summary = json.loads(out)
    assert summary["imported"] is True


def test_cli_path_escape_exits_two_on_stderr(tmp_path, capsys):
    from inventory.__main__ import main

    rc = main(
        ["import", "--project-root", str(tmp_path), "--store-dir", "../escape"]
    )
    assert rc == 2
    captured = capsys.readouterr()
    assert captured.out == ""  # no partial stdout
    assert captured.err.startswith("PATH_ESCAPE:")


def test_cli_duplicate_id_exits_two(tmp_path, capsys):
    from inventory.__main__ import main

    store_dir = tmp_path / "inventory"
    store_dir.mkdir(parents=True)
    (store_dir / "inventory.jsonl").write_text(
        '{"id":"t:a","entity_type":"t","upstreams":[],"metadata":{}}\n'
        '{"id":"t:a","entity_type":"t","upstreams":[],"metadata":{}}\n',
        encoding="utf-8",
    )
    rc = main(["import", "--project-root", str(tmp_path), "--store-dir", "inventory"])
    assert rc == 2
    assert capsys.readouterr().err.startswith("DUPLICATE_ENTITY_ID:")


def test_cli_dry_run_writes_nothing(tmp_path, capsys):
    from inventory.__main__ import main

    store_dir = tmp_path / "inventory"
    _seed_jsonl(store_dir, [StoreRecord(id="t:a", entity_type="t")])
    rc = main(
        ["import", "--project-root", str(tmp_path), "--store-dir", "inventory", "--dry-run"]
    )
    assert rc == 0
    assert not (store_dir / "inventory.db").exists()
