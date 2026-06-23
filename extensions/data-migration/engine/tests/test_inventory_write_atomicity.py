"""ENTITY_NOT_FOUND probe + atomicity coverage for the write verbs (Task 7).

* Probe-before-write: every verb names a missing target with ``ENTITY_NOT_FOUND`` and
  writes nothing (Principle 6). ``add-dep``/``remove-dep`` probe **both** endpoints — a
  dep to a non-existent entity is a fail-visible error, not a silent dangling edge.
* Atomicity is inherited from ``InventoryStore.write()`` (temp-file + ``os.replace``):
  a mid-write rename failure leaves the prior committed JSONL byte-for-byte intact.
"""

import pytest

from inventory.record import StoreRecord, to_canonical_jsonl
from inventory.write_cli import main


def _seed_store(tmp_path, entities):
    store_dir = tmp_path / "inventory"
    store_dir.mkdir(parents=True, exist_ok=True)
    records = [
        StoreRecord(id=eid, entity_type=etype, upstreams=list(ups))
        for eid, etype, ups in entities
    ]
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(records), encoding="utf-8"
    )
    return store_dir


# -- ENTITY_NOT_FOUND probe -------------------------------------------------


def test_set_metadata_missing_entity(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["set-metadata", "table:ghost", "k=v", "--project-root", str(tmp_path)])
    assert rc == 2  # ENTITY_NOT_FOUND


def test_add_dep_missing_from(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["add-dep", "table:ghost", "table:a", "--project-root", str(tmp_path)])
    assert rc == 2  # ENTITY_NOT_FOUND naming the missing id


def test_add_dep_missing_to(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["add-dep", "table:a", "table:ghost", "--project-root", str(tmp_path)])
    assert rc == 2  # ENTITY_NOT_FOUND naming the missing id


def test_remove_dep_missing_to(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["remove-dep", "table:a", "table:ghost", "--project-root", str(tmp_path)])
    assert rc == 2  # ENTITY_NOT_FOUND naming the missing id


# -- atomicity (inherited from the store) -----------------------------------


def test_failed_write_leaves_prior_jsonl_intact(tmp_path, monkeypatch):
    _seed_store(tmp_path, [("table:a", "table", []), ("table:b", "table", [])])
    jsonl = tmp_path / "inventory" / "inventory.jsonl"
    before = jsonl.read_bytes()
    # Force the atomic rename to fail mid-write.
    import inventory.jsonl_io as jio

    def _boom(*_a, **_k):
        raise OSError("boom")

    monkeypatch.setattr(jio.os, "replace", _boom)
    with pytest.raises(OSError):
        main(["set-metadata", "table:a", "k=v", "--project-root", str(tmp_path)])
    after = jsonl.read_bytes()
    assert after == before  # prior committed JSONL intact
