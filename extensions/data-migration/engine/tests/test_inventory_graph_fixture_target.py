"""Fixture-target test (charter non-negotiable) for the typed-node ``InventoryGraph``.

Builds the graph from the ``adev-migrations-eval`` fixture entity set — three
``ingestion_pipeline`` staging entities feeding one
``transformation_pipeline:order_summary`` — and asserts construction parity: four
``entity`` nodes (tables and pipelines alike are ``node_type="entity"``, distinguished
only by the ``entity_type`` attribute), the three ``order_summary -> staging`` edges,
and a closed topology (no placeholders).

Mirrors ``test_inventory_fixture_target.py`` (same canonical entity set, same
skip-if-absent guard). The test skips gracefully when the fixture submodule is absent.
"""

from pathlib import Path

import pytest

from inventory.graph import InventoryGraph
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


def test_graph_built_from_eval_fixture(tmp_path):
    _seed(tmp_path / "inventory")
    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    g = InventoryGraph.from_store(store)

    # All four are entity nodes; pipelines distinguished only by the entity_type attr.
    assert g.node_count() == 4
    assert all(g.node_type(n) == "entity" for n in g.nodes())
    assert g.entity_type(_SUMMARY) == "transformation_pipeline"
    assert g.entity_type(_STAGING[0]) == "ingestion_pipeline"
    for s in _STAGING:
        assert g.has_edge(_SUMMARY, s)  # order_summary -> each staging
    # Closed fixture topology: no dangling upstreams, so no placeholders.
    assert g.build_summary()["placeholder_count"] == 0


def test_table_and_pipeline_both_entity_distinguished_by_attr(tmp_path):
    store_dir = tmp_path / "inventory"
    store_dir.mkdir(parents=True, exist_ok=True)
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(
            [
                StoreRecord(id="table:dim_date", entity_type="table"),
                StoreRecord(
                    id="transformation_pipeline:fct_sales",
                    entity_type="transformation_pipeline",
                    upstreams=["table:dim_date"],
                ),
            ]
        ),
        encoding="utf-8",
    )
    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    g = InventoryGraph.from_store(store)

    types = {g.node_type(n) for n in g.nodes()}
    assert types == {"entity"}
    assert {g.entity_type(n) for n in g.nodes()} == {
        "table",
        "transformation_pipeline",
    }
