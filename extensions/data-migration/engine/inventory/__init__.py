"""Inventory store package: canonical JSONL truth + derived SQLite index + sync.

Re-exports the public surface: the :class:`InventoryStore` facade, the store-local
:class:`StoreRecord`, and the named error codes / :class:`StoreError`.
"""

from __future__ import annotations

from .errors import (
    DUPLICATE_ENTITY_ID,
    INVALID_ENTITY_ID,
    INVALID_METADATA,
    INVALID_NODE_TYPE,
    MALFORMED_JSONL,
    SCHEMA_MIGRATION_FAILED,
    StoreError,
)
from .graph import NODE_TYPES, InventoryGraph
from .record import StoreRecord
from .store import InventoryStore

__all__ = [
    "InventoryStore",
    "InventoryGraph",
    "NODE_TYPES",
    "StoreRecord",
    "StoreError",
    "DUPLICATE_ENTITY_ID",
    "INVALID_ENTITY_ID",
    "INVALID_METADATA",
    "INVALID_NODE_TYPE",
    "MALFORMED_JSONL",
    "SCHEMA_MIGRATION_FAILED",
]
