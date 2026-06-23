"""``InventoryGraph``: typed-node graph built from the inventory store.

The graph is a **pure function of the store** (constitution Principle 2): it is
rebuilt on every construction from ``InventoryStore.read()`` with no private
cross-call state. Each entity record becomes exactly one ``node_type="entity"``
node carrying ``id``/``entity_type``/``metadata`` attributes; each declared upstream
becomes a directed ``downstream -> upstream`` edge (matching the
``dependency_graph`` orientation convention).

**The single chokepoint.** :meth:`InventoryGraph._add_typed_node` is the *only* path
that writes a node into the internal container. It rejects any ``node_type`` outside
the closed :data:`NODE_TYPES` taxonomy with ``StoreError(INVALID_NODE_TYPE, ...)``
(exit 2), structurally preventing vendor/task-tracker kinds (epic/issue/…) from ever
becoming nodes (constitution Principle 3). A build-failing grep guard test
(``test_inventory_graph_guard.py``) forbids any other node-insertion site.

**Reserved taxonomy.** ``phase_event`` is a member of ``NODE_TYPES`` to reserve space
for a future engine overlay; **no v1 code constructs a ``phase_event`` node** — v1
construction yields only ``entity`` (and placeholder-``entity``) nodes.

**Delegated id validation.** The graph does NOT re-validate the ``<entity_type>:<slug>``
id grammar — ``inventory-store`` is the sole id-grammar validator; the graph consumes
already-validated records.

**Iterative construction.** Node and edge passes use plain iteration (no recursion) so
an adversarial deep/wide graph cannot exhaust the Python stack. Graph *algorithms* are
out of scope here (provided by the pluggable backend, separate spec).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple

from .errors import INVALID_NODE_TYPE, StoreError

# Closed node taxonomy. ``phase_event`` is reserved (no v1 producer); ``entity`` is the
# only kind v1 construction emits. The chokepoint rejects anything else.
NODE_TYPES: Set[str] = {"entity", "phase_event"}


def _entity_type_of(entity_id: str) -> str:
    """Best-effort ``<entity_type>`` prefix of an already-validated id.

    Used only to attribute a placeholder node's ``entity_type``. The store is the sole
    id-grammar validator; this never re-validates — it just splits on the first colon.
    """
    return entity_id.split(":", 1)[0] if ":" in entity_id else entity_id


@dataclass
class _Node:
    """An internal typed node: ``node_type`` plus the entity attributes."""

    node_type: str
    entity_type: str
    metadata: Dict[str, object] = field(default_factory=dict)
    placeholder: bool = False


class InventoryGraph:
    """Typed-node + directed-edge view, rebuilt from the store on every construction."""

    # -- public construction ----------------------------------------------

    def __init__(self, store) -> None:
        """Build the graph from ``store`` — a pure function of the store contents.

        Two iterative passes (no recursion, so a deep/wide graph cannot exhaust the
        Python stack):

        1. **Node pass.** Read every record via ``store.read()`` and add one
           ``entity`` node per record through the chokepoint, carrying ``id``,
           ``entity_type``, and ``metadata`` as attributes.
        2. **Edge pass.** For each record's declared upstreams, add a directed
           ``downstream -> upstream`` edge (self-edge drop + dangling-placeholder
           materialization are layered on in Task 4).
        """
        self._init_empty()
        records = store.read()

        # Pass 1 (iterative): one entity node per record, via the chokepoint only.
        for rec in records:
            self._add_typed_node(
                rec.id,
                "entity",
                entity_type=rec.entity_type,
                metadata=rec.metadata,
                placeholder=False,
            )

        # Pass 2 (iterative): downstream -> upstream edges.
        for rec in records:
            for upstream in rec.upstreams:
                self._add_edge(rec.id, upstream)

    @classmethod
    def from_store(cls, store) -> "InventoryGraph":
        """Construct an :class:`InventoryGraph` from an inventory store."""
        return cls(store)

    # -- internal construction helpers ------------------------------------

    def _init_empty(self) -> None:
        """Initialize the empty internal node/edge containers and placeholder set.

        Exposed for exercising the :meth:`_add_typed_node` chokepoint in isolation
        (without a full store build).
        """
        self._nodes: Dict[str, _Node] = {}
        self._edges: Set[Tuple[str, str]] = set()
        self._placeholders: Set[str] = set()

    def _add_typed_node(
        self,
        node_id: str,
        node_type: str,
        *,
        entity_type: str,
        metadata: Dict[str, object],
        placeholder: bool,
    ) -> None:
        """The SOLE node-insertion path (chokepoint).

        Rejects any ``node_type`` outside :data:`NODE_TYPES` with
        ``StoreError(INVALID_NODE_TYPE, node_type)`` (exit 2). Otherwise inserts the
        node into the internal container, carrying ``id``/``entity_type``/``metadata``/
        ``placeholder`` as attributes. Idempotent on a real node already present
        (a placeholder is never re-added once the chokepoint has stored it).

        The id grammar is NOT re-validated here — the store is the sole validator.
        """
        if node_type not in NODE_TYPES:
            raise StoreError(INVALID_NODE_TYPE, node_type)
        # The one and only write into the node container. The grep guard test asserts
        # no other site assigns into ``self._nodes``.
        self._nodes[node_id] = _Node(
            node_type=node_type,
            entity_type=entity_type,
            metadata=metadata,
            placeholder=placeholder,
        )
        if placeholder:
            self._placeholders.add(node_id)

    def _add_edge(self, downstream: str, upstream: str) -> None:
        """Record a directed ``downstream -> upstream`` edge, with defenses.

        * **Self-edge drop** (spec Behavior 6): an entity declaring itself as an
          upstream produces no edge.
        * **Dangling-upstream placeholder** (spec Behavior 5): an upstream with no
          entity record is first materialized as a ``placeholder=True`` ``entity``
          node *through the chokepoint* (idempotently — not re-added if already
          present), then the edge is added. The graph counts only its own
          materialized placeholders; it does NOT re-derive or echo the store's own
          dangling count (no double-count).
        """
        if downstream == upstream:
            return  # self-edge: dropped
        if upstream not in self._nodes:
            # Dangling upstream: materialize a placeholder entity node via the
            # chokepoint before adding the edge.
            self._add_typed_node(
                upstream,
                "entity",
                entity_type=_entity_type_of(upstream),
                metadata={},
                placeholder=True,
            )
        self._edges.add((downstream, upstream))

    # -- node accessors ---------------------------------------------------

    def has_node(self, node_id: str) -> bool:
        return node_id in self._nodes

    def node_type(self, node_id: str) -> str:
        return self._nodes[node_id].node_type

    def entity_type(self, node_id: str) -> str:
        return self._nodes[node_id].entity_type

    def metadata(self, node_id: str) -> Dict[str, object]:
        return self._nodes[node_id].metadata

    def is_placeholder(self, node_id: str) -> bool:
        return self._nodes[node_id].placeholder

    def nodes(self) -> Set[str]:
        return set(self._nodes)

    def node_count(self) -> int:
        return len(self._nodes)

    # -- edge accessors ---------------------------------------------------

    def has_edge(self, downstream: str, upstream: str) -> bool:
        return (downstream, upstream) in self._edges

    def edges(self) -> Set[Tuple[str, str]]:
        return set(self._edges)

    def edge_count(self) -> int:
        return len(self._edges)

    # -- build summary ----------------------------------------------------

    def build_summary(self) -> Dict[str, object]:
        """Structured summary of this build (deterministic, sorted placeholder list).

        Reports the graph's OWN materialized-placeholder count — it does not re-derive
        or echo the store's dangling-upstream count (the two layers do not double-count;
        constitution Principle 6 surfaces the placeholder set without silent drops).
        """
        placeholders = sorted(self._placeholders)
        return {
            "node_count": self.node_count(),
            "edge_count": self.edge_count(),
            "placeholder_count": len(placeholders),
            "placeholders": placeholders,
        }
