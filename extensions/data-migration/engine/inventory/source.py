"""``InventoryStoreSource``: a store-backed ``EntitySource`` over the inventory store.

This is the read-side adapter that makes the **inventory store** the engine's source
of topology truth (constitution Principle 2/3: disk is truth; inventory is the system
of record, the task backend is downstream-only). It implements the
``backends.roles.EntitySource`` Protocol by wrapping :meth:`InventoryStore.read` and
mapping each :class:`StoreRecord` → :class:`backends.types.EntityRecord`
(``id`` / ``entity_type`` / ``upstreams`` / ``metadata``).

All store access routes **through the ``InventoryStore`` API** — this module never
opens ``inventory.db`` / ``inventory.jsonl`` directly — so the access-surface guard
(``test_inventory_access_surface_guard``) stays green and this file is NOT added to its
``_ALLOWLIST``.

Faults: a malformed store or a path-escape ``store_dir`` raises ``StoreError`` out of
:meth:`list_entities`; it is **not** caught here, so the engine's
``dependency_graph.load_entities`` wrapper maps it to ``ENTITY_SOURCE_UNAVAILABLE``
(exit 2). An empty/absent store yields ``[]`` (empty frontier, reported, exit 0 — never
an error). The ``InventoryStore`` is constructed lazily on read so a bad ``store_dir``
surfaces as a ``StoreError`` from :meth:`list_entities` (consistent with the read-side
fault contract) rather than at construction time.
"""

from __future__ import annotations

from typing import List

from backends.types import EntityRecord

from .store import InventoryStore


class InventoryStoreSource:
    """Serve the engine's entity registry from the inventory store.

    Satisfies the ``EntitySource`` Protocol (``list_entities() -> List[EntityRecord]``).
    """

    def __init__(self, project_root, store_dir: str = "inventory") -> None:
        self.project_root = project_root
        self.store_dir = store_dir

    def list_entities(self) -> List[EntityRecord]:
        """Return one ``EntityRecord`` per store record, mapped field-for-field.

        Constructs the ``InventoryStore`` here (so a path-escape ``store_dir`` surfaces
        as ``StoreError`` on read) and serves through its API. ``upstreams`` / ``metadata``
        are copied so the engine never aliases the store's record state.
        """
        store = InventoryStore(self.project_root, self.store_dir)
        return [
            EntityRecord(
                id=rec.id,
                entity_type=rec.entity_type,
                upstreams=list(rec.upstreams),
                metadata=dict(rec.metadata),
            )
            for rec in store.read()
        ]
