"""Unit tests for ``InventoryStoreSource`` — the store-backed ``EntitySource``.

The source wraps ``InventoryStore.read()`` and maps each ``StoreRecord`` →
``backends.EntityRecord`` (id / entity_type / upstreams / metadata). It satisfies the
``EntitySource`` Protocol, returns ``[]`` for an empty/absent store, and lets a store
fault (``StoreError``) propagate so the engine's ``load_entities`` wrapper maps it to
``ENTITY_SOURCE_UNAVAILABLE`` (exit 2) — the source itself never catches+swallows.

All access routes through the ``InventoryStore`` API (never opening
``inventory.db``/``inventory.jsonl`` directly), so the access-surface guard stays green
and ``source.py`` is NOT added to its ``_ALLOWLIST``.
"""

import pytest

from backends.roles import EntitySource
from backends.types import EntityRecord
from inventory.errors import StoreError
from inventory.record import StoreRecord
from inventory.source import InventoryStoreSource
from inventory.store import InventoryStore


def test_satisfies_entity_source_protocol(tmp_path):
    s = InventoryStoreSource(project_root=tmp_path, store_dir="inventory")
    assert isinstance(s, EntitySource)


def test_maps_store_record_to_entity_record(tmp_path):
    InventoryStore(tmp_path, "inventory").write(
        [
            StoreRecord(id="t:a", entity_type="t", upstreams=[], metadata={}),
            StoreRecord(
                id="t:b", entity_type="t", upstreams=["t:a"], metadata={"k": "v"}
            ),
        ]
    )
    out = {e.id: e for e in InventoryStoreSource(tmp_path, "inventory").list_entities()}
    assert out["t:b"].entity_type == "t"
    assert out["t:b"].upstreams == ["t:a"]
    assert out["t:b"].metadata == {"k": "v"}
    assert isinstance(out["t:b"], EntityRecord)


def test_mapped_upstreams_and_metadata_are_independent_copies(tmp_path):
    # The source must not alias the store record's mutable fields into the EntityRecord.
    InventoryStore(tmp_path, "inventory").write(
        [StoreRecord(id="t:b", entity_type="t", upstreams=["t:a"], metadata={"k": "v"})]
    )
    rec = InventoryStoreSource(tmp_path, "inventory").list_entities()[0]
    assert rec.upstreams == ["t:a"]
    assert rec.metadata == {"k": "v"}
    # Mutating the returned record's fields must not raise / must be isolated copies.
    rec.upstreams.append("t:z")
    rec.metadata["x"] = 1
    again = InventoryStoreSource(tmp_path, "inventory").list_entities()[0]
    assert again.upstreams == ["t:a"]
    assert again.metadata == {"k": "v"}


def test_empty_store_returns_empty(tmp_path):
    assert InventoryStoreSource(tmp_path, "inventory").list_entities() == []


def test_store_fault_propagates(tmp_path):
    # A path-escape store_dir raises StoreError out of list_entities (the engine's
    # load_entities wrapper maps it to ENTITY_SOURCE_UNAVAILABLE). The source must NOT
    # catch+swallow it.
    with pytest.raises(StoreError):
        InventoryStoreSource(tmp_path, "../escape").list_entities()
