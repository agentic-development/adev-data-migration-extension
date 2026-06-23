"""Shared parity suite: both backends return identical results for the core set.

Parameterized over both backends via ``select_backend(g, force=<leg>)``. The **stdlib**
leg is MANDATORY and always runs — it alone fully pins the contract against fixed
EXPECTED values. The **rustworkx** leg is SKIP-gated on ``import rustworkx``; when
present it must hit the SAME expected values (that IS the parity proof). A parity
mismatch surfaces as a normal test failure naming the divergent algorithm/input.

A fixture-target leg builds the graph from the canonical ``adev-migrations-eval``
entity set (mirroring ``test_inventory_graph_fixture_target``), skipping cleanly when
the submodule is absent.
"""

import importlib.util
from pathlib import Path

import pytest

from inventory.backends.factory import select_backend
from inventory.graph import InventoryGraph
from inventory.record import StoreRecord, to_canonical_jsonl
from inventory.store import InventoryStore

_HAS_RUSTWORKX = importlib.util.find_spec("rustworkx") is not None

REPO_ROOT = Path(__file__).resolve().parents[4]
FIXTURE_ROOT = REPO_ROOT / "fixtures" / "adev-migrations-eval"

_STAGING = [
    "ingestion_pipeline:stg_customers",
    "ingestion_pipeline:stg_orders",
    "ingestion_pipeline:stg_products",
]
_SUMMARY = "transformation_pipeline:order_summary"


# Parameterize over both backends; the rustworkx leg is SKIP-gated on availability.
_BACKENDS = [
    pytest.param("stdlib", id="stdlib"),  # MANDATORY leg — always runs
    pytest.param(
        "rustworkx",
        id="rustworkx",
        marks=pytest.mark.skipif(not _HAS_RUSTWORKX, reason="rustworkx not installed"),
    ),
]


@pytest.fixture(params=_BACKENDS)
def backend_for(request):
    return lambda g: select_backend(g, force=request.param)


# ---------------------------------------------------------------------------
# Shared in-memory graph stub (downstream -> upstream edges).
# ---------------------------------------------------------------------------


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


def _norm(blocked_rows):
    """Normalise the blocked() row list into a hashable, order-independent form."""
    return sorted(
        (row["node"], tuple(sorted(row["blocking_upstreams"]))) for row in blocked_rows
    )


# Shared fixture graph: a diamond plus a chain tail.
#   d -> b, d -> c, b -> a, c -> a   (downstream -> upstream); a is the single root.
_SHARED_EDGES = {("d", "b"), ("d", "c"), ("b", "a"), ("c", "a")}
_SHARED_NODES = {"a", "b", "c", "d"}


def _shared_fixture_graph():
    return _StubGraph(_SHARED_EDGES, _SHARED_NODES)


EXPECTED_METRICS = {
    "node_count": 4,
    "edge_count": 4,
    "ready_count": 1,  # only root ``a`` has no upstream
    "blocked_count": 3,  # b, c, d
}


def test_core_set_parity(backend_for):
    be = backend_for(_shared_fixture_graph())
    assert be.upstream("d") == ["b", "c"]
    assert be.upstream("a") == []
    assert be.downstream("a") == ["b", "c"]
    assert be.downstream("d") == []
    assert be.ancestors("d") == ["a", "b", "c"]
    assert be.descendants("a") == ["b", "c", "d"]
    assert be.ready() == ["a"]
    assert _norm(be.blocked()) == _norm(
        [
            {"node": "b", "blocking_upstreams": ["a"]},
            {"node": "c", "blocking_upstreams": ["a"]},
            {"node": "d", "blocking_upstreams": ["b", "c"]},
        ]
    )
    # topological_sort: assert the partial-order invariant (every edge's upstream
    # precedes its downstream) — multiple valid orders may exist.
    order = be.topological_sort()
    assert set(order) == _SHARED_NODES
    pos = {n: i for i, n in enumerate(order)}
    for downstream, upstream in _SHARED_EDGES:
        assert pos[upstream] < pos[downstream]
    assert be.metrics() == EXPECTED_METRICS


def test_cycle_detected_by_both_backends(backend_for):
    g = _StubGraph(edges={("a", "b"), ("b", "a")}, nodes={"a", "b"})
    with pytest.raises(Exception) as exc:
        backend_for(g).detect_cycle()
    assert getattr(exc.value, "code", "") == "DEPENDENCY_CYCLE"


# ---------------------------------------------------------------------------
# Fixture-target leg over the canonical adev-migrations-eval entity set.
# ---------------------------------------------------------------------------


def _fixture_records():
    return [
        StoreRecord(id=s, entity_type="ingestion_pipeline") for s in _STAGING
    ] + [
        StoreRecord(
            id=_SUMMARY,
            entity_type="transformation_pipeline",
            upstreams=list(_STAGING),
            metadata={"warehouse": "ENV_WAREHOUSE_NAME"},
        )
    ]


def _build_graph_from_eval_fixture(tmp_path):
    store_dir = tmp_path / "inventory"
    store_dir.mkdir(parents=True, exist_ok=True)
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(_fixture_records()), encoding="utf-8"
    )
    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    return InventoryGraph.from_store(store)


@pytest.mark.skipif(
    not (FIXTURE_ROOT / "dbt_project").exists(),
    reason="adev-migrations-eval fixture submodule not checked out",
)
def test_parity_over_eval_fixture(backend_for, tmp_path):
    be = backend_for(_build_graph_from_eval_fixture(tmp_path))
    assert be.metrics()["node_count"] == 4
    # order_summary's ancestors = the three staging entities.
    assert sorted(be.ancestors(_SUMMARY)) == sorted(_STAGING)
    # The three staging entities are the ready roots; order_summary is blocked on them.
    assert sorted(be.ready()) == sorted(_STAGING)
    blocked = {row["node"]: sorted(row["blocking_upstreams"]) for row in be.blocked()}
    assert blocked == {_SUMMARY: sorted(_STAGING)}
