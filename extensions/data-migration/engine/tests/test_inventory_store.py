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


# --- bootstrap-writes-inventory-store: subset-safe upsert -----------------


def test_upsert_is_subset_safe(tmp_path):
    """Seed {A, B}; upsert([B', C]); store holds {A, B', C} — A untouched,
    B replaced wholesale (old upstreams gone), C created."""
    store_dir = tmp_path / "inventory"
    _seed_jsonl(
        store_dir,
        [
            StoreRecord(id="t:a", entity_type="t", upstreams=[]),
            StoreRecord(id="t:b", entity_type="t", upstreams=["t:a"]),
        ],
    )
    store = _store(tmp_path)
    summary = store.upsert(
        [
            StoreRecord(id="t:b", entity_type="t", upstreams=[]),  # B' drops t:a
            StoreRecord(id="t:c", entity_type="t", upstreams=["t:b"]),
        ]
    )
    by_id = {r.id: r for r in store.read()}
    assert set(by_id) == {"t:a", "t:b", "t:c"}
    assert by_id["t:a"].upstreams == []  # untouched
    assert by_id["t:b"].upstreams == []  # replaced wholesale (t:a upstream gone)
    assert by_id["t:c"].upstreams == ["t:b"]  # created
    assert summary["created"] == ["t:c"]
    assert summary["updated"] == ["t:b"]
    assert summary["unchanged"] == []


def test_upsert_carried_over_existing_is_update_not_duplicate(tmp_path):
    """upsert([X]) over a store already holding X succeeds as updated, NOT a
    DUPLICATE_ENTITY_ID."""
    store_dir = tmp_path / "inventory"
    _seed_jsonl(store_dir, [StoreRecord(id="t:x", entity_type="t", upstreams=[])])
    store = _store(tmp_path)
    summary = store.upsert(
        [StoreRecord(id="t:x", entity_type="t", upstreams=["t:y"])]
    )
    assert summary["updated"] == ["t:x"]
    assert summary["created"] == []


def test_upsert_duplicate_within_carried_set_raises(tmp_path):
    """A duplicate id WITHIN the carried set raises DUPLICATE_ENTITY_ID naming X."""
    store = _store(tmp_path)
    with pytest.raises(StoreError) as e:
        store.upsert(
            [
                StoreRecord(id="t:x", entity_type="t"),
                StoreRecord(id="t:x", entity_type="t"),
            ]
        )
    assert e.value.code == "DUPLICATE_ENTITY_ID"
    assert "t:x" in str(e.value)


def test_upsert_is_idempotent_byte_stable(tmp_path):
    """upsert(recs) twice over unchanged inputs leaves byte-stable JSONL and the
    second run reports all unchanged."""
    store = _store(tmp_path)
    recs = [
        StoreRecord(id="t:b", entity_type="t", upstreams=["t:a"]),
        StoreRecord(id="t:a", entity_type="t"),
    ]
    store.upsert(recs)
    jsonl = tmp_path / "inventory" / "inventory.jsonl"
    first = jsonl.read_bytes()
    summary2 = store.upsert(recs)
    assert jsonl.read_bytes() == first  # byte-stable
    assert sorted(summary2["unchanged"]) == ["t:a", "t:b"]
    assert summary2["created"] == []
    assert summary2["updated"] == []


def test_upsert_returns_summary_counts(tmp_path):
    """upsert returns created/updated/unchanged/dangling_upstreams/count keys."""
    store = _store(tmp_path)
    summary = store.upsert(
        [StoreRecord(id="t:b", entity_type="t", upstreams=["t:missing"])]
    )
    assert set(summary) >= {
        "operation",
        "dry_run",
        "created",
        "updated",
        "unchanged",
        "dangling_upstreams",
        "dangling_upstream_count",
    }
    assert summary["operation"] == "upsert"
    assert summary["created"] == ["t:b"]
    assert summary["dangling_upstream_count"] == 1
    assert any("t:missing" in d for d in summary["dangling_upstreams"])


def test_upsert_dry_run_writes_nothing(tmp_path):
    """A dry-run upsert reports intended writes but writes no JSONL/DB."""
    store_dir = tmp_path / "inventory"
    store = InventoryStore(project_root=tmp_path, store_dir="inventory", dry_run=True)
    summary = store.upsert([StoreRecord(id="t:a", entity_type="t")])
    assert summary["dry_run"] is True
    assert summary["created"] == ["t:a"]
    assert not (store_dir / "inventory.jsonl").exists()
    assert not (store_dir / "inventory.db").exists()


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
