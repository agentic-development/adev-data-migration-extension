"""The internal ``GraphBackend`` interface.

Defines the *core algorithm set* every backend implements identically (the parity
contract) plus *extended* graph-native hooks that default to raising
``StoreError(BACKEND_UNSUPPORTED, <algo>)`` — only the rustworkx backend overrides
them. Backends read an already-built ``InventoryGraph`` (or any object exposing
``nodes()``/``edges()`` with the ``(downstream, upstream)`` edge orientation); they
add algorithms and never re-derive topology (constitution Principle 2).

``ready``/``blocked`` here are **purely topological** (all-upstreams-resolved) — they
never read the lifecycle log or a ``gate_phase``. A phase-aware frontier remains
``migration-engine``'s responsibility (the spec's out-of-scope engine-read gate).

The class is an ABC: the nine core methods are abstract (each concrete backend must
supply them) and the extended hooks carry a concrete default-raise so a core-only
backend inherits the fail-visibly behaviour for free.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, List

from ..errors import BACKEND_UNSUPPORTED, StoreError

# The pinned ``metrics()`` shape (mirrors ``inventory-read-cli``). Parity is asserted
# against exactly these keys.
METRICS_KEYS = ("node_count", "edge_count", "ready_count", "blocked_count")


class GraphBackend(ABC):
    """Abstract base for the two graph backends (stdlib + rustworkx).

    Concrete backends accept the graph at construction and implement the nine core
    methods with identical results. Extended (rustworkx-only) algorithms default to
    raising ``BACKEND_UNSUPPORTED``; the rustworkx backend overrides them.
    """

    # -- core algorithm set (identical results across backends) ----------------

    @abstractmethod
    def upstream(self, node_id: str) -> List[str]:
        """Direct upstream neighbours of ``node_id`` (sorted)."""

    @abstractmethod
    def downstream(self, node_id: str) -> List[str]:
        """Direct downstream neighbours of ``node_id`` (sorted)."""

    @abstractmethod
    def ancestors(self, node_id: str) -> List[str]:
        """Transitive upstreams of ``node_id`` (sorted)."""

    @abstractmethod
    def descendants(self, node_id: str) -> List[str]:
        """Transitive downstreams of ``node_id`` (sorted)."""

    @abstractmethod
    def ready(self) -> List[str]:
        """Nodes whose every upstream is present and resolved (topological; sorted)."""

    @abstractmethod
    def blocked(self) -> List[Dict[str, object]]:
        """Complement of :meth:`ready`; each row names its unsatisfied upstreams."""

    @abstractmethod
    def detect_cycle(self) -> None:
        """Raise ``DEPENDENCY_CYCLE`` (bounded members) when the graph has a cycle."""

    @abstractmethod
    def topological_sort(self) -> List[str]:
        """A valid upstream-first ordering of every node."""

    @abstractmethod
    def metrics(self) -> Dict[str, int]:
        """The pinned ``{node_count, edge_count, ready_count, blocked_count}`` shape."""

    # -- extended algorithms (rustworkx-only; default fail-visibly) ------------

    def _unsupported(self, algo: str) -> "StoreError":
        """Build the named ``BACKEND_UNSUPPORTED`` error for ``algo`` (exit 2)."""
        return StoreError(BACKEND_UNSUPPORTED, algo)

    def strongly_connected_components(self) -> List[List[str]]:
        """Extended: strongly connected components. Default: ``BACKEND_UNSUPPORTED``."""
        raise self._unsupported("strongly_connected_components")

    def betweenness_centrality(self) -> Dict[str, float]:
        """Extended: betweenness centrality. Default: ``BACKEND_UNSUPPORTED``."""
        raise self._unsupported("betweenness_centrality")
