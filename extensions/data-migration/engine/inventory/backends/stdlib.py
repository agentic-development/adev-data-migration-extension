"""The mandatory stdlib graph backend — zero third-party dependencies.

Implements the :class:`GraphBackend` core algorithm set over plain adjacency dicts
built from ``graph.edges()`` (the ``(downstream, upstream)`` orientation). All
traversal is **iterative** (explicit work-stack / queue, no Python recursion) so an
adversarial deep or wide graph cannot exhaust the interpreter stack (spec Behavior:
iterative traversal).

``ready``/``blocked`` are **purely topological**: a node is ready iff it declares no
upstream; blocked otherwise, naming the unsatisfied upstreams. No lifecycle-log or
``gate_phase`` access (the inventory layer disclaims phase state).

Cycle detection delegates to ``dependency_graph.detect_cycle`` (reusing its iterative
DFS, ``DEPENDENCY_CYCLE`` code, and bounded member list) — the plain topological
helper, never the engine's phase-gated ``compute_ready``/``compute_blocked``.

Extended graph-native algorithms (SCC, centrality) inherit the base default-raise
(``BACKEND_UNSUPPORTED``).
"""

from __future__ import annotations

from typing import Dict, List, Set

from dependency_graph import detect_cycle as _detect_cycle
from backends.types import DependencyEdge

from .base import GraphBackend


class StdlibBackend(GraphBackend):
    """Core graph algorithms over stdlib adjacency dicts.

    Builds, once at construction, two adjacency maps from ``graph.edges()``:

    * ``_up``   — node -> its direct upstreams   (forward, downstream->upstream)
    * ``_down`` — node -> its direct downstreams  (reverse)
    """

    def __init__(self, graph) -> None:
        self._nodes: Set[str] = set(graph.nodes())
        self._edges = set(graph.edges())
        self._up: Dict[str, Set[str]] = {n: set() for n in self._nodes}
        self._down: Dict[str, Set[str]] = {n: set() for n in self._nodes}
        for downstream, upstream in self._edges:
            # An edge may reference a node not present in nodes() (defensive — the
            # InventoryGraph materializes placeholders, but a stub may not).
            self._up.setdefault(downstream, set()).add(upstream)
            self._down.setdefault(upstream, set()).add(downstream)
            self._up.setdefault(upstream, self._up.get(upstream, set()))
            self._down.setdefault(downstream, self._down.get(downstream, set()))
            self._nodes.add(downstream)
            self._nodes.add(upstream)

    # -- direct neighbours -----------------------------------------------------

    def upstream(self, node_id: str) -> List[str]:
        return sorted(self._up.get(node_id, set()))

    def downstream(self, node_id: str) -> List[str]:
        return sorted(self._down.get(node_id, set()))

    # -- transitive closure (iterative) ----------------------------------------

    def _closure(self, node_id: str, adjacency: Dict[str, Set[str]]) -> List[str]:
        """Iterative transitive closure of ``node_id`` over ``adjacency`` (excl. self)."""
        seen: Set[str] = set()
        stack: List[str] = list(adjacency.get(node_id, set()))
        while stack:
            cur = stack.pop()
            if cur in seen or cur == node_id:
                continue
            seen.add(cur)
            stack.extend(adjacency.get(cur, set()) - seen)
        return sorted(seen)

    def ancestors(self, node_id: str) -> List[str]:
        return self._closure(node_id, self._up)

    def descendants(self, node_id: str) -> List[str]:
        return self._closure(node_id, self._down)

    # -- topological readiness (purely topological, NO phase gating) -----------

    def ready(self) -> List[str]:
        """Nodes with every upstream resolved — topologically, the nodes with no upstream."""
        return sorted(n for n in self._nodes if not self._up.get(n))

    def blocked(self) -> List[Dict[str, object]]:
        """Nodes with >=1 upstream, each row naming its unsatisfied upstreams."""
        rows: List[Dict[str, object]] = []
        for n in sorted(self._nodes):
            ups = self._up.get(n, set())
            if ups:
                rows.append({"node": n, "blocking_upstreams": sorted(ups)})
        return rows

    # -- cycle detection (reuse the plain dependency_graph helper) --------------

    def detect_cycle(self) -> None:
        edges = [DependencyEdge(from_=d, to=u) for d, u in self._edges]
        _detect_cycle(edges)

    # -- topological sort (iterative Kahn, upstream-first) ---------------------

    def topological_sort(self) -> List[str]:
        """Upstream-first ordering via iterative Kahn's algorithm.

        Edges are ``downstream -> upstream``; an upstream must precede its downstream,
        so we peel nodes with no remaining *upstream* dependency first. Ties broken by
        sorted id for determinism.
        """
        indeg: Dict[str, int] = {n: len(self._up.get(n, set())) for n in self._nodes}
        # Frontier: nodes with no outstanding upstream dependency.
        frontier = sorted(n for n, d in indeg.items() if d == 0)
        order: List[str] = []
        remaining = dict(indeg)
        while frontier:
            cur = frontier.pop(0)
            order.append(cur)
            # Removing ``cur`` (now resolved) frees its downstreams.
            newly = []
            for dn in sorted(self._down.get(cur, set())):
                remaining[dn] -= 1
                if remaining[dn] == 0:
                    newly.append(dn)
            for n in newly:
                # Insert keeping the frontier sorted for deterministic output.
                frontier.append(n)
            frontier.sort()
        if len(order) != len(self._nodes):
            # A cycle prevents a complete ordering — surface it with the named code.
            self.detect_cycle()
        return order

    # -- metrics (pinned shape) ------------------------------------------------

    def metrics(self) -> Dict[str, int]:
        return {
            "node_count": len(self._nodes),
            "edge_count": len(self._edges),
            "ready_count": len(self.ready()),
            "blocked_count": len(self.blocked()),
        }
