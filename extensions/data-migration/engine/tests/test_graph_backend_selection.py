"""Backend selection, override, forced-unavailable, and extended-algo gating.

The stdlib leg always runs; the rustworkx-present assertion is SKIP-gated on
``import rustworkx`` availability (rustworkx may not be installed). Also guards
(Task 7) that rustworkx stays an OPTIONAL dependency — never a hard runtime dep.
"""

import importlib.util
import tomllib
from pathlib import Path

import pytest

from inventory.backends.factory import select_backend
from inventory.backends.stdlib import StdlibBackend
from inventory.errors import StoreError

_HAS_RUSTWORKX = importlib.util.find_spec("rustworkx") is not None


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


def _some_graph():
    return _StubGraph(edges={("a", "b"), ("b", "c")}, nodes={"a", "b", "c"})


# ---------------------------------------------------------------------------
# Selection + override.
# ---------------------------------------------------------------------------


def test_auto_selects_stdlib_when_rustworkx_absent(monkeypatch):
    monkeypatch.setattr(
        "inventory.backends.factory._rustworkx_available", lambda: False
    )
    be = select_backend(_some_graph())
    assert isinstance(be, StdlibBackend)


@pytest.mark.skipif(not _HAS_RUSTWORKX, reason="rustworkx not installed")
def test_auto_selects_rustworkx_when_available():
    from inventory.backends.rustworkx_backend import RustworkxBackend

    be = select_backend(_some_graph())
    assert isinstance(be, RustworkxBackend)


def test_force_stdlib_override():
    be = select_backend(_some_graph(), force="stdlib")
    assert isinstance(be, StdlibBackend)


def test_force_rustworkx_when_unavailable_raises_named_error(monkeypatch):
    monkeypatch.setattr(
        "inventory.backends.factory._rustworkx_available", lambda: False
    )
    with pytest.raises(StoreError) as exc:
        select_backend(_some_graph(), force="rustworkx")
    assert exc.value.code in {"BACKEND_UNSUPPORTED", "BACKEND_UNAVAILABLE"}
    assert "rustworkx" in str(exc.value)


def test_unknown_force_value_raises_named_error():
    with pytest.raises(StoreError) as exc:
        select_backend(_some_graph(), force="bogus")
    assert exc.value.code in {"BACKEND_UNSUPPORTED", "BACKEND_UNAVAILABLE"}


def test_extended_algo_on_stdlib_raises_backend_unsupported():
    be = select_backend(_some_graph(), force="stdlib")
    with pytest.raises(StoreError) as exc:
        be.strongly_connected_components()
    assert exc.value.code == "BACKEND_UNSUPPORTED"


# ---------------------------------------------------------------------------
# Task 7: rustworkx must stay OPTIONAL (never a hard runtime dependency).
# ---------------------------------------------------------------------------

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def test_rustworkx_is_optional_not_a_hard_runtime_dependency():
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    hard = data["project"]["dependencies"]
    assert not any("rustworkx" in d for d in hard), (
        "rustworkx must NOT be a hard runtime dep"
    )
    optional = data["project"].get("optional-dependencies", {})
    flat = [d for group in optional.values() for d in group]
    assert any("rustworkx" in d for d in flat), (
        "rustworkx must be declared as an optional dependency"
    )
