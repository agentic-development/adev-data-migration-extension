"""rustworkx-backend-specific tests, incl. the extended graph-native algorithms.

The ENTIRE module is SKIP-gated on ``import rustworkx`` availability: rustworkx is an
OPTIONAL dependency and may not be installed. When absent, every test here skips
cleanly (never fails) — the mandatory stdlib backend carries the contract.
"""

import importlib.util

import pytest

_HAS_RUSTWORKX = importlib.util.find_spec("rustworkx") is not None

pytestmark = pytest.mark.skipif(not _HAS_RUSTWORKX, reason="rustworkx not installed")


class _StubGraph:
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


def test_rustworkx_backend_core_set_matches_expected():
    from inventory.backends.rustworkx_backend import RustworkxBackend

    g = _g(edges={("a", "b"), ("b", "c")}, nodes={"a", "b", "c"})
    be = RustworkxBackend(g)
    assert be.upstream("a") == ["b"]
    assert be.downstream("c") == ["b"]
    assert be.ancestors("a") == ["b", "c"]
    assert be.descendants("c") == ["a", "b"]
    assert "c" in be.ready()
    order = be.topological_sort()
    assert order.index("c") < order.index("b") < order.index("a")
    m = be.metrics()
    assert set(m) == {"node_count", "edge_count", "ready_count", "blocked_count"}
    assert m["node_count"] == 3 and m["edge_count"] == 2


def test_rustworkx_detect_cycle_raises_dependency_cycle():
    from inventory.backends.rustworkx_backend import RustworkxBackend

    g = _g(edges={("a", "b"), ("b", "a")}, nodes={"a", "b"})
    be = RustworkxBackend(g)
    with pytest.raises(Exception) as exc:
        be.detect_cycle()
    assert getattr(exc.value, "code", "") == "DEPENDENCY_CYCLE"


def test_rustworkx_extended_algo_returns_result_not_unsupported():
    from inventory.backends.rustworkx_backend import RustworkxBackend

    g = _g(edges={("a", "b"), ("b", "a")}, nodes={"a", "b"})  # 1 SCC of size 2
    be = RustworkxBackend(g)
    sccs = be.strongly_connected_components()
    assert any(len(c) == 2 for c in sccs)
