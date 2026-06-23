"""The optional rustworkx graph backend (Rust-backed ``PyDiGraph``).

Implements the :class:`GraphBackend` core algorithm set with results **identical** to
:class:`StdlibBackend` (the parity contract) plus extended graph-native algorithms
(SCC, betweenness centrality) that the stdlib backend cannot provide.

rustworkx is an **optional** dependency. The ``import rustworkx`` is deferred to
construction (guarded) so importing this module never errors when rustworkx is absent
— a forced-but-unavailable selection is reported by the factory as ``BACKEND_UNAVAILABLE``
before this module is ever imported, and a direct construction without rustworkx
fails fast with the same named error.

**Edge orientation.** The ``InventoryGraph`` edge set is ``(downstream, upstream)``.
The ``PyDiGraph`` is built with that same orientation (an arc ``downstream ->
upstream``). Consequently, in rustworkx terms:

* ``upstream(id)``    = direct successors of ``id``      (arc head along downstream->upstream)
* ``downstream(id)``  = direct predecessors of ``id``
* ``ancestors(id)``   = ``rx.descendants`` (transitive upstreams, reachable along the arcs)
* ``descendants(id)`` = ``rx.ancestors``   (transitive downstreams)

``ready``/``blocked`` are purely topological (all-upstreams-resolved), with no
lifecycle/phase access — matching the stdlib semantics exactly.
"""

from __future__ import annotations

from typing import Dict, List

from lifecycle_errors import DEPENDENCY_CYCLE, LifecycleError

from .base import GraphBackend


def _require_rustworkx():
    """Import and return the ``rustworkx`` module, or fail fast with a named error."""
    try:
        import rustworkx as rx  # noqa: PLC0415 — deferred so the module imports without rx
    except ImportError as exc:  # pragma: no cover - exercised only when rx is absent
        from ..errors import BACKEND_UNAVAILABLE, StoreError

        raise StoreError(BACKEND_UNAVAILABLE, "rustworkx") from exc
    return rx


# Bound on the cycle-member id list surfaced in a DEPENDENCY_CYCLE message (spec: <=10),
# mirroring ``dependency_graph._bound_members`` so both backends report identically.
_CYCLE_MEMBER_LIMIT = 10


def _bound_members(members: List[str]) -> str:
    if len(members) <= _CYCLE_MEMBER_LIMIT:
        return ",".join(members)
    head = members[:_CYCLE_MEMBER_LIMIT]
    extra = len(members) - _CYCLE_MEMBER_LIMIT
    return ",".join(head) + f",+{extra} more"


class RustworkxBackend(GraphBackend):
    """Core algorithm set over a ``PyDiGraph`` + extended graph-native algorithms."""

    def __init__(self, graph) -> None:
        self._rx = _require_rustworkx()
        nodes = sorted(graph.nodes())
        edges = set(graph.edges())

        self._g = self._rx.PyDiGraph()
        self._idx: Dict[str, int] = {n: self._g.add_node(n) for n in nodes}
        # Defensive: an edge may reference a node not in nodes() (a stub graph).
        for downstream, upstream in edges:
            for n in (downstream, upstream):
                if n not in self._idx:
                    self._idx[n] = self._g.add_node(n)
        self._label: Dict[int, str] = {i: n for n, i in self._idx.items()}
        for downstream, upstream in edges:
            self._g.add_edge(self._idx[downstream], self._idx[upstream], None)
        self._edge_count = len(edges)

    # -- direct neighbours -----------------------------------------------------

    def upstream(self, node_id: str) -> List[str]:
        i = self._idx[node_id]
        return sorted(self._label[s] for s in self._g.successor_indices(i))

    def downstream(self, node_id: str) -> List[str]:
        i = self._idx[node_id]
        return sorted(self._label[p] for p in self._g.predecessor_indices(i))

    # -- transitive closure ----------------------------------------------------

    def ancestors(self, node_id: str) -> List[str]:
        # Transitive upstreams = nodes reachable along downstream->upstream arcs.
        i = self._idx[node_id]
        return sorted(self._label[a] for a in self._rx.descendants(self._g, i))

    def descendants(self, node_id: str) -> List[str]:
        # Transitive downstreams = nodes that can reach ``node_id`` along the arcs.
        i = self._idx[node_id]
        return sorted(self._label[d] for d in self._rx.ancestors(self._g, i))

    # -- topological readiness (purely topological) ----------------------------

    def ready(self) -> List[str]:
        return sorted(
            n for n, i in self._idx.items() if len(self._g.successor_indices(i)) == 0
        )

    def blocked(self) -> List[Dict[str, object]]:
        rows: List[Dict[str, object]] = []
        for n in sorted(self._idx):
            ups = self.upstream(n)
            if ups:
                rows.append({"node": n, "blocking_upstreams": ups})
        return rows

    # -- cycle detection -------------------------------------------------------

    def detect_cycle(self) -> None:
        cycle = list(self._rx.digraph_find_cycle(self._g))
        if cycle:
            members = sorted({self._label[a] for a, _ in cycle} | {
                self._label[b] for _, b in cycle
            })
            raise LifecycleError(DEPENDENCY_CYCLE, _bound_members(members))

    # -- topological sort (upstream-first) -------------------------------------

    def topological_sort(self) -> List[str]:
        # rustworkx topo on downstream->upstream arcs yields downstream-first; reverse
        # for the upstream-first ordering the contract pins.
        order = [self._label[i] for i in self._rx.topological_sort(self._g)]
        order.reverse()
        return order

    # -- metrics (pinned shape) ------------------------------------------------

    def metrics(self) -> Dict[str, int]:
        return {
            "node_count": len(self._idx),
            "edge_count": self._edge_count,
            "ready_count": len(self.ready()),
            "blocked_count": len(self.blocked()),
        }

    # -- extended graph-native algorithms (available here) ---------------------

    def strongly_connected_components(self) -> List[List[str]]:
        return [
            sorted(self._label[i] for i in comp)
            for comp in self._rx.strongly_connected_components(self._g)
        ]

    def betweenness_centrality(self) -> Dict[str, float]:
        scores = self._rx.betweenness_centrality(self._g)
        return {self._label[i]: scores[i] for i in self._label}
