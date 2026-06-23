"""Inventory store package: canonical JSONL truth + derived SQLite index + sync.

Re-exports are populated incrementally as the store modules land (Task 5 wires the
``InventoryStore`` facade). Error codes and the store-local record are available
immediately so sibling modules and tests can import them.
"""

from __future__ import annotations
