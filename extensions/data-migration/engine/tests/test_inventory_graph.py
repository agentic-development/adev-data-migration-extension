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
