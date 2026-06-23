"""Unit tests for the stdlib graph backend and the shared backend surface.

Covers (built up across Tasks 1-3):
  * Task 1 — the ``BACKEND_UNSUPPORTED`` named error code + ``StoreError`` rendering.
  * Task 2 — the ``GraphBackend`` core method surface + default extended-algo raise.
  * Task 3 — the ``StdlibBackend`` core algorithm set over adjacency dicts.

All tests in this module run unconditionally (the stdlib backend is mandatory and
carries no third-party dependency).
"""

import pytest

from inventory.errors import BACKEND_UNSUPPORTED, StoreError


# ---------------------------------------------------------------------------
# Task 1: BACKEND_UNSUPPORTED error code.
# ---------------------------------------------------------------------------


def test_backend_unsupported_constant_is_self_named():
    assert BACKEND_UNSUPPORTED == "BACKEND_UNSUPPORTED"


def test_store_error_renders_backend_unsupported_with_algo_name():
    err = StoreError(BACKEND_UNSUPPORTED, "strongly_connected_components")
    assert str(err) == "BACKEND_UNSUPPORTED:strongly_connected_components"
    assert err.exit_code == 2


# ---------------------------------------------------------------------------
# Shared test graph helper (a thin stub exposing nodes()/edges()).
# ---------------------------------------------------------------------------


class _StubGraph:
    """Minimal stand-in for ``InventoryGraph`` exposing only ``nodes()``/``edges()``.

    Edges follow the ``InventoryGraph`` orientation convention: ``(downstream, upstream)``.
    """

    def __init__(self, edges, nodes):
        self._edges = set(edges)
        self._nodes = set(nodes)

    def nodes(self):
        return set(self._nodes)

    def edges(self):
        return set(self._edges)

    def node_count(self):
        return len(self._nodes)

    def edge_count(self):
        return len(self._edges)


def _g(edges, nodes):
    return _StubGraph(edges, nodes)


def _make_core_only_backend():
    """A backend implementing only the core set (stdlib) for the default-raise test."""
    from inventory.backends.stdlib import StdlibBackend

    return StdlibBackend(_g(edges={("a", "b")}, nodes={"a", "b"}))


# ---------------------------------------------------------------------------
# Task 2: GraphBackend surface + extended-algo default.
# ---------------------------------------------------------------------------


def test_graph_backend_declares_core_method_surface():
    from inventory.backends.base import GraphBackend

    core = {
        "upstream",
        "downstream",
        "ancestors",
        "descendants",
        "ready",
        "blocked",
        "detect_cycle",
        "topological_sort",
        "metrics",
    }
    assert core <= set(dir(GraphBackend))


def test_extended_algos_default_to_backend_unsupported():
    backend = _make_core_only_backend()
    with pytest.raises(StoreError) as exc:
        backend.strongly_connected_components()
    assert exc.value.code == "BACKEND_UNSUPPORTED"
    assert "strongly_connected_components" in str(exc.value)


# ---------------------------------------------------------------------------
# Task 3: StdlibBackend core algorithm set.
# ---------------------------------------------------------------------------


def test_upstream_downstream_ancestors_descendants():
    from inventory.backends.stdlib import StdlibBackend

    # Graph: a -> b -> c (downstream -> upstream); c is a root, a is a leaf.
    g = _g(edges={("a", "b"), ("b", "c")}, nodes={"a", "b", "c"})
    be = StdlibBackend(g)
    assert be.upstream("a") == ["b"]  # direct upstream
    assert be.ancestors("a") == ["b", "c"]  # transitive upstreams (sorted)
    assert be.downstream("c") == ["b"]  # direct downstream
    assert be.descendants("c") == ["a", "b"]  # transitive downstreams (sorted)


def test_ready_is_topological_all_upstreams_resolved():
    from inventory.backends.stdlib import StdlibBackend

    g = _g(edges={("a", "b"), ("b", "c")}, nodes={"a", "b", "c"})
    be = StdlibBackend(g)
    # Root c (no upstreams) is ready; a/b have unresolved upstreams.
    assert "c" in be.ready()
    blocked = be.blocked()
    assert any(
        row["node"] == "b" and "c" in row["blocking_upstreams"] for row in blocked
    )


def test_topological_sort_and_detect_cycle_and_metrics():
    from inventory.backends.stdlib import StdlibBackend

    g = _g(edges={("a", "b"), ("b", "c")}, nodes={"a", "b", "c"})
    be = StdlibBackend(g)
    order = be.topological_sort()
    assert order.index("c") < order.index("b") < order.index("a")  # upstream-first
    be.detect_cycle()  # no raise on a DAG
    m = be.metrics()
    assert set(m) == {"node_count", "edge_count", "ready_count", "blocked_count"}
    assert m["node_count"] == 3 and m["edge_count"] == 2


def test_detect_cycle_raises_dependency_cycle_bounded():
    from inventory.backends.stdlib import StdlibBackend

    g = _g(edges={("a", "b"), ("b", "a")}, nodes={"a", "b"})
    be = StdlibBackend(g)
    with pytest.raises(Exception) as exc:
        be.detect_cycle()
    assert exc.value.code == "DEPENDENCY_CYCLE"


def test_traversal_is_iterative_on_deep_graph():
    from inventory.backends.stdlib import StdlibBackend

    # A long chain (5000 nodes) must not raise RecursionError.
    n = 5000
    edges = {(f"n{i}", f"n{i + 1}") for i in range(n - 1)}
    nodes = {f"n{i}" for i in range(n)}
    be = StdlibBackend(_g(edges, nodes))
    assert len(be.ancestors("n0")) == n - 1  # no RecursionError
