"""Runs the reusable adapter-conformance suite against the FakeBackend.

The adev-native and beads specs reuse the same suite by passing their own
``make_adapter`` factory. Nothing here is fake-specific (the fake's call_log is
NOT asserted by the conformance suite — that is a fake-only concern tested in
test_fake.py).
"""

from backends import conformance, resolve_backend
from backends.fake import FakeBackend
from backends.types import DependencyEdge, EntityRecord

# ---------------------------------------------------------------------------
# adev-migrations-eval fixture data (charter fixture-target).
#
# Mirrors fixtures/adev-migrations-eval/dbt_project/models/: three staging models
# and the order_summary mart, with the stg_* -> order_summary depends_on edges.
# Defined here as reusable constants so the adev-native and beads specs can
# round-trip the same fixture through the conformance suite.
# ---------------------------------------------------------------------------

EVAL_ENTITIES = [
    EntityRecord(id="model:stg_customers", entity_type="model"),
    EntityRecord(id="model:stg_orders", entity_type="model"),
    EntityRecord(id="model:stg_products", entity_type="model"),
    EntityRecord(
        id="model:order_summary",
        entity_type="model",
        upstreams=["model:stg_customers", "model:stg_orders", "model:stg_products"],
    ),
]

EVAL_EDGES = [
    DependencyEdge(from_="model:order_summary", to="model:stg_customers"),
    DependencyEdge(from_="model:order_summary", to="model:stg_orders"),
    DependencyEdge(from_="model:order_summary", to="model:stg_products"),
]


def _make_adapter():
    return FakeBackend()


def test_fake_passes_adapter_conformance_suite():
    # run_conformance raises AssertionError on the first contract violation.
    conformance.run_conformance(_make_adapter)


def test_fixture_target_round_trip_through_fake():
    """Charter-mandated: round-trip the adev-migrations-eval entity set + edges
    through register -> list -> create_edges -> sync_edges -> list."""
    backend = resolve_backend({"backend": "fake"})

    # register -> list: exactly the four eval entities with their upstreams.
    backend.register_entities(EVAL_ENTITIES)
    listed = {e.id: e for e in backend.list_entities()}
    assert set(listed) == {
        "model:stg_customers",
        "model:stg_orders",
        "model:stg_products",
        "model:order_summary",
    }
    assert listed["model:order_summary"].upstreams == [
        "model:stg_customers",
        "model:stg_orders",
        "model:stg_products",
    ]
    for stg in ("model:stg_customers", "model:stg_orders", "model:stg_products"):
        assert listed[stg].upstreams == []

    # create_edges: the edge set equals the three stg_* -> order_summary edges.
    res = backend.create_edges(EVAL_EDGES)
    assert set(res.created) == set(EVAL_EDGES)
    assert backend.edges() == set(EVAL_EDGES)

    # sync_edges with a reduced set converges: a removed edge disappears.
    reduced = [
        DependencyEdge(from_="model:order_summary", to="model:stg_customers"),
        DependencyEdge(from_="model:order_summary", to="model:stg_orders"),
    ]
    backend.sync_edges(reduced)
    assert backend.edges() == set(reduced)
    # The dropped stg_products edge is gone (convergence, not additive-only).
    assert DependencyEdge(from_="model:order_summary", to="model:stg_products") not in backend.edges()

    # Entities are untouched by the edge sync; list still returns the four.
    assert len(backend.list_entities()) == 4
