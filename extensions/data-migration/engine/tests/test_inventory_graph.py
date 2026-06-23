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
