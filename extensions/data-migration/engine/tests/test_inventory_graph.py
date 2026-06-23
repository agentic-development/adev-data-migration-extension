"""Unit tests for the typed-node ``InventoryGraph`` + chokepoint.

Covers the closed ``NODE_TYPES`` taxonomy, the lone ``_add_typed_node`` insertion
chokepoint, graph construction (entity nodes + downstream->upstream edges), self-edge
drop, dangling-upstream placeholder materialization, the build summary, and the
purity/idempotency contract (pure function of the store).
"""

from pathlib import Path

import pytest

from inventory.errors import INVALID_NODE_TYPE, StoreError
from inventory.record import StoreRecord, to_canonical_jsonl
from inventory.store import InventoryStore


# ---------------------------------------------------------------------------
# Task 1: INVALID_NODE_TYPE error code.
# ---------------------------------------------------------------------------


def test_invalid_node_type_constant_is_self_named():
    assert INVALID_NODE_TYPE == "INVALID_NODE_TYPE"


def test_store_error_renders_invalid_node_type_with_value():
    err = StoreError(INVALID_NODE_TYPE, "epic")
    assert str(err) == "INVALID_NODE_TYPE:epic"
    assert err.exit_code == 2


# ---------------------------------------------------------------------------
# Task 2: NODE_TYPES closed set + _add_typed_node chokepoint.
# ---------------------------------------------------------------------------


def test_node_types_is_closed_set():
    from inventory.graph import NODE_TYPES

    assert NODE_TYPES == {"entity", "phase_event"}


def test_add_typed_node_accepts_entity():
    from inventory.graph import InventoryGraph

    g = InventoryGraph.__new__(InventoryGraph)
    g._init_empty()
    g._add_typed_node(
        "table:a", "entity", entity_type="table", metadata={}, placeholder=False
    )
    assert g.has_node("table:a")


def test_add_typed_node_accepts_reserved_phase_event_type():
    # phase_event is reserved in the taxonomy (no v1 producer) but the chokepoint
    # must still accept it as a member of the closed set.
    from inventory.graph import InventoryGraph

    g = InventoryGraph.__new__(InventoryGraph)
    g._init_empty()
    g._add_typed_node(
        "phase_event:x", "phase_event", entity_type="phase_event",
        metadata={}, placeholder=False,
    )
    assert g.has_node("phase_event:x")
    assert g.node_type("phase_event:x") == "phase_event"


def test_add_typed_node_rejects_unknown_type():
    from inventory.graph import InventoryGraph
    from inventory.errors import StoreError as _StoreError

    g = InventoryGraph.__new__(InventoryGraph)
    g._init_empty()
    with pytest.raises(_StoreError) as exc:
        g._add_typed_node(
            "epic:1", "epic", entity_type="epic", metadata={}, placeholder=False
        )
    assert exc.value.code == "INVALID_NODE_TYPE"
    assert "epic" in str(exc.value)


def test_graph_symbols_reexported_from_package():
    from inventory import INVALID_NODE_TYPE as pkg_code
    from inventory import InventoryGraph as PkgGraph
    from inventory import NODE_TYPES as pkg_types

    assert pkg_code == "INVALID_NODE_TYPE"
    assert pkg_types == {"entity", "phase_event"}
    assert PkgGraph is InventoryGraph_ref()


def InventoryGraph_ref():
    from inventory.graph import InventoryGraph

    return InventoryGraph


# ---------------------------------------------------------------------------
# Shared test helper: seed the store, then build the graph from it.
# ---------------------------------------------------------------------------


def _build_graph(tmp_path, records):
    """Seed ``inventory.jsonl`` from ``records`` and build the graph from the store."""
    from inventory.graph import InventoryGraph

    store_dir = tmp_path / "inventory"
    store_dir.mkdir(parents=True, exist_ok=True)
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(records), encoding="utf-8"
    )
    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    return InventoryGraph.from_store(store)


# ---------------------------------------------------------------------------
# Task 3: construction — entity nodes + downstream->upstream edges (iterative).
# ---------------------------------------------------------------------------


def test_each_entity_becomes_one_entity_node_with_attrs(tmp_path):
    g = _build_graph(
        tmp_path,
        records=[
            StoreRecord(id="table:b", entity_type="table"),
            StoreRecord(
                id="table:a", entity_type="table", upstreams=["table:b"],
                metadata={"k": "v"},
            ),
        ],
    )
    assert g.node_type("table:a") == "entity"
    assert g.entity_type("table:a") == "table"
    assert g.metadata("table:a") == {"k": "v"}
    assert g.node_count() == 2


def test_upstream_becomes_downstream_to_upstream_edge(tmp_path):
    g = _build_graph(
        tmp_path,
        records=[
            StoreRecord(id="table:b", entity_type="table"),
            StoreRecord(id="table:a", entity_type="table", upstreams=["table:b"]),
        ],
    )
    assert g.has_edge("table:a", "table:b")  # downstream -> upstream
    assert not g.has_edge("table:b", "table:a")


def test_rebuild_is_identical_pure_function(tmp_path):
    recs = [StoreRecord(id="table:a", entity_type="table")]
    g1 = _build_graph(tmp_path, records=recs)
    g2 = _build_graph(tmp_path, records=recs)
    assert g1.nodes() == g2.nodes()
    assert g1.edges() == g2.edges()


def test_construction_is_iterative_on_deep_chain(tmp_path):
    # A deep linear chain (a0 -> a1 -> ... -> aN). Recursive construction would risk a
    # RecursionError; iterative construction must build it cleanly.
    depth = 2000
    records = [StoreRecord(id="table:a0", entity_type="table")]
    for i in range(1, depth):
        records.append(
            StoreRecord(
                id=f"table:a{i}", entity_type="table",
                upstreams=[f"table:a{i - 1}"],
            )
        )
    g = _build_graph(tmp_path, records=records)
    assert g.node_count() == depth
    assert g.edge_count() == depth - 1
    assert g.has_edge("table:a1999", "table:a1998")


# ---------------------------------------------------------------------------
# Task 4: self-edge drop + dangling-upstream placeholder + build summary.
# ---------------------------------------------------------------------------


def test_self_edge_is_dropped(tmp_path):
    g = _build_graph(
        tmp_path,
        records=[
            StoreRecord(id="table:a", entity_type="table", upstreams=["table:a"]),
        ],
    )
    assert not g.has_edge("table:a", "table:a")
    assert g.edge_count() == 0


def test_dangling_upstream_becomes_placeholder_node_and_is_counted(tmp_path):
    g = _build_graph(
        tmp_path,
        records=[
            StoreRecord(id="table:a", entity_type="table", upstreams=["table:ghost"]),
        ],
    )
    assert g.is_placeholder("table:ghost") is True
    assert g.node_type("table:ghost") == "entity"  # placeholder is an entity node
    assert g.has_edge("table:a", "table:ghost")  # edge added after placeholder
    summary = g.build_summary()
    assert summary["placeholder_count"] == 1
    assert "table:ghost" in summary["placeholders"]


def test_real_entity_is_not_placeholder(tmp_path):
    g = _build_graph(
        tmp_path,
        records=[
            StoreRecord(id="table:b", entity_type="table"),
            StoreRecord(id="table:a", entity_type="table", upstreams=["table:b"]),
        ],
    )
    assert g.is_placeholder("table:b") is False
    assert g.build_summary()["placeholder_count"] == 0


def test_build_summary_reports_node_and_edge_counts(tmp_path):
    g = _build_graph(
        tmp_path,
        records=[
            StoreRecord(id="table:b", entity_type="table"),
            StoreRecord(id="table:a", entity_type="table", upstreams=["table:b"]),
        ],
    )
    summary = g.build_summary()
    assert summary["node_count"] == 2
    assert summary["edge_count"] == 1
    assert summary["placeholders"] == []


def test_placeholder_not_re_added_when_referenced_twice(tmp_path):
    # Two downstreams referencing the same dangling upstream: one placeholder, two edges.
    g = _build_graph(
        tmp_path,
        records=[
            StoreRecord(id="table:a", entity_type="table", upstreams=["table:ghost"]),
            StoreRecord(id="table:c", entity_type="table", upstreams=["table:ghost"]),
        ],
    )
    assert g.build_summary()["placeholder_count"] == 1
    assert g.has_edge("table:a", "table:ghost")
    assert g.has_edge("table:c", "table:ghost")
    assert g.edge_count() == 2
