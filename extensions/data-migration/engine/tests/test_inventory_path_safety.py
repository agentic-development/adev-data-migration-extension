"""Path-safety tests for the inventory store (Task 6).

Every store path (jsonl read, jsonl write, db open, db-wal/db-shm) must be a
repo-root descendant. ``..``/absolute escapes are rejected at construction; a
symlinked ``inventory.jsonl``/``inventory.db`` leaf pointing outside the root is
rejected with ``PATH_ESCAPE`` on the write / db-open path, and nothing is written.
"""

import os

import pytest

from inventory.store import InventoryStore
from inventory.record import StoreRecord
from inventory.errors import StoreError


def test_dotdot_store_dir_rejected(tmp_path):
    with pytest.raises(StoreError) as e:
        InventoryStore(project_root=tmp_path, store_dir="../escape")
    assert e.value.code == "PATH_ESCAPE"


def test_absolute_escape_store_dir_rejected(tmp_path):
    with pytest.raises(StoreError) as e:
        InventoryStore(project_root=tmp_path, store_dir="/etc")
    assert e.value.code == "PATH_ESCAPE"


def test_symlinked_db_leaf_pointing_outside_rejected(tmp_path):
    store_dir = tmp_path / "inventory"
    store_dir.mkdir(parents=True)
    # Seed a valid JSONL so import would otherwise have something to do.
    from inventory.record import to_canonical_jsonl

    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl([StoreRecord(id="t:a", entity_type="t")]),
        encoding="utf-8",
    )
    # Point the db leaf at an outside-root target via symlink. safe_resolve follows
    # the symlink and rejects the escape at the earliest opportunity (construction),
    # before any DB open/write — so nothing is ever written through it.
    outside = tmp_path.parent / "outside.db"
    os.symlink(outside, store_dir / "inventory.db")

    with pytest.raises(StoreError) as e:
        InventoryStore(project_root=tmp_path, store_dir="inventory").import_jsonl()
    assert e.value.code == "PATH_ESCAPE"
    assert not outside.exists()  # nothing written through the symlink


def test_in_root_symlinked_db_leaf_rejected_on_write(tmp_path):
    # A symlinked db leaf whose target is *inside* the root is allowed by
    # safe_resolve but must still be rejected on the write/open path (no redirect).
    store_dir = tmp_path / "inventory"
    store_dir.mkdir(parents=True)
    from inventory.record import to_canonical_jsonl

    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl([StoreRecord(id="t:a", entity_type="t")]),
        encoding="utf-8",
    )
    inside_target = store_dir / "real.db"
    os.symlink(inside_target, store_dir / "inventory.db")

    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    with pytest.raises(StoreError) as e:
        store.import_jsonl()
    assert e.value.code == "PATH_ESCAPE"
    assert not inside_target.exists()  # write rejected before any open


def test_symlinked_jsonl_leaf_rejected_on_flush(tmp_path):
    store_dir = tmp_path / "inventory"
    store_dir.mkdir(parents=True)
    # Build a real DB first (no symlink yet) so flush has records to write.
    from inventory.record import to_canonical_jsonl

    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl([StoreRecord(id="t:a", entity_type="t")]),
        encoding="utf-8",
    )
    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    store.import_jsonl()  # builds inventory.db

    # Swap the jsonl leaf for a symlink to an *in-root* target after construction:
    # safe_resolve would accept it, but the write path's explicit islink guard must
    # reject it so the flush is never redirected through a leaf symlink.
    (store_dir / "inventory.jsonl").unlink()
    inside_target = store_dir / "real.jsonl"
    os.symlink(inside_target, store_dir / "inventory.jsonl")

    store2 = InventoryStore(project_root=tmp_path, store_dir="inventory")
    with pytest.raises(StoreError) as e:
        store2.flush()
    assert e.value.code == "PATH_ESCAPE"
    assert not inside_target.exists()  # flush rejected, nothing written


def test_wal_shm_siblings_are_root_contained(tmp_path):
    # The db-wal/db-shm siblings live next to the (contained) db leaf, so they are
    # themselves root-contained. Assert the resolved db path is under the root.
    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    root_real = os.path.realpath(tmp_path)
    for sibling in ("inventory.db-wal", "inventory.db-shm"):
        candidate = store.db_path.parent / sibling
        assert os.path.commonpath([root_real, str(candidate)]) == root_real
