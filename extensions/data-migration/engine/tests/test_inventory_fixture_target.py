"""Fixture-target test (charter non-negotiable) for the inventory store.

Seeds ``inventory.jsonl`` from the ``adev-migrations-eval`` fixture entity set — three
``ingestion_pipeline`` staging entities feeding one
``transformation_pipeline:order_summary`` — and asserts the store round-trips it:
``import`` builds the DB, ``read`` returns the records with correct ``upstreams``,
``flush`` reproduces byte-identical canonical JSONL, and the dependency edges match
the fixture topology.

The entity set mirrors ``test_frontier_fixture_target.py`` (the same canonical
fixture). The test skips gracefully when the fixture submodule is not checked out.
"""

from pathlib import Path

import pytest

from inventory.record import StoreRecord, to_canonical_jsonl
from inventory.store import InventoryStore

REPO_ROOT = Path(__file__).resolve().parents[4]
FIXTURE_ROOT = REPO_ROOT / "fixtures" / "adev-migrations-eval"

_STAGING = [
    "ingestion_pipeline:stg_customers",
    "ingestion_pipeline:stg_orders",
    "ingestion_pipeline:stg_products",
]
_SUMMARY = "transformation_pipeline:order_summary"

# Skip the whole module if the fixture submodule is absent (not checked out).
pytestmark = pytest.mark.skipif(
    not (FIXTURE_ROOT / "dbt_project").exists(),
    reason="adev-migrations-eval fixture submodule not checked out",
)


def _fixture_records():
    return [
        StoreRecord(id=s, entity_type="ingestion_pipeline") for s in _STAGING
    ] + [
        StoreRecord(
            id=_SUMMARY,
            entity_type="transformation_pipeline",
            upstreams=list(_STAGING),
            metadata={"warehouse": "ENV_WAREHOUSE_NAME"},
        )
    ]


def _seed(store_dir):
    store_dir.mkdir(parents=True, exist_ok=True)
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(_fixture_records()), encoding="utf-8"
    )


def test_fixture_import_read_round_trip(tmp_path):
    store_dir = tmp_path / "inventory"
    _seed(store_dir)
    store = InventoryStore(project_root=tmp_path, store_dir="inventory")

    summary = store.import_jsonl()
    assert summary["imported"] is True
    assert summary["entity_count"] == 4
    assert summary["dangling_upstream_count"] == 0  # fixture topology is closed

    records = {r.id: r for r in store.read()}
    assert set(records) == set(_STAGING) | {_SUMMARY}
    assert set(records[_SUMMARY].upstreams) == set(_STAGING)
    assert records[_SUMMARY].metadata == {"warehouse": "ENV_WAREHOUSE_NAME"}


def test_fixture_flush_is_byte_identical(tmp_path):
    store_dir = tmp_path / "inventory"
    _seed(store_dir)
    original = (store_dir / "inventory.jsonl").read_bytes()

    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    store.import_jsonl()
    store.flush()

    assert (store_dir / "inventory.jsonl").read_bytes() == original


def test_fixture_edges_match_topology(tmp_path):
    store_dir = tmp_path / "inventory"
    _seed(store_dir)
    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    store.import_jsonl()

    records = {r.id: r for r in store.read()}
    # Each staging entity is a leaf (no upstreams); order_summary depends on all three.
    for s in _STAGING:
        assert records[s].upstreams == []
    assert sorted(records[_SUMMARY].upstreams) == sorted(_STAGING)
