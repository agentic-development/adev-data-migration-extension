"""Conformance + fixture round-trip for the adev-native adapter.

Runs the shared ``run_conformance`` suite (reused unchanged) against
``AdevNativeBackend`` over fresh scratch boards, asserts the factory resolves the
real adapter, and exercises the charter-mandated ``adev-migrations-eval`` fixture
round-trip (register -> list -> sync_edges -> list) with a no-op re-run.

Every adapter is bound to its own scratch board — never a real project board.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from .. import (
    AdevNativeBackend,
    DependencyEdge,
    EntityRecord,
    resolve_backend,
    run_conformance,
)
from ..roles import BackendAdapter
from .scratch_board import adev_root, scratch_board

_ADEV_ROOT = adev_root()
_needs_board = pytest.mark.skipif(
    _ADEV_ROOT is None,
    reason="ADEV_ROOT not set — cannot resolve the adev issue-board lib",
)

# The eval fixture's entity set + its stg_* -> order_summary lineage (charter
# fixture-target). The edge set is the authored migration contract (all three
# staging models feed the mart), independent of which refs the SQL spells out.
_EVAL_ENTITIES = [
    EntityRecord(id="model:stg_customers", entity_type="model"),
    EntityRecord(id="model:stg_orders", entity_type="model"),
    EntityRecord(id="model:stg_products", entity_type="model"),
    EntityRecord(id="model:order_summary", entity_type="model"),
]
_EVAL_EDGES = [
    DependencyEdge(from_="model:order_summary", to="model:stg_customers"),
    DependencyEdge(from_="model:order_summary", to="model:stg_orders"),
    DependencyEdge(from_="model:order_summary", to="model:stg_products"),
]


@_needs_board
def test_factory_resolves_real_adev_native_adapter(tmp_path):
    # The deferred slot is gone: adev-native resolves to a real adapter.
    be = resolve_backend({"backend": "adev-native", "project_root": str(tmp_path)})
    assert isinstance(be, AdevNativeBackend)
    assert isinstance(be, BackendAdapter)


@_needs_board
def test_conformance_suite_passes_unchanged():
    roots = []

    def make_adapter():
        cm = scratch_board()
        root = cm.__enter__()
        roots.append(cm)
        return AdevNativeBackend(project_root=root)

    try:
        run_conformance(make_adapter)  # raises on any contract violation
    finally:
        for cm in roots:
            cm.__exit__(None, None, None)


@_needs_board
def test_eval_fixture_round_trip_and_noop_rerun():
    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)

        # register -> list
        reg = be.register_entities(_EVAL_ENTITIES)
        assert set(reg.created) == {e.id for e in _EVAL_ENTITIES}
        listed = {r.id: r for r in be.list_entities()}
        assert set(listed) == {e.id for e in _EVAL_ENTITIES}

        # create_edges -> list (upstreams reconstructed)
        be.create_edges(_EVAL_EDGES)
        summary = {r.id: r for r in be.list_entities()}["model:order_summary"]
        assert set(summary.upstreams) == {
            "model:stg_customers",
            "model:stg_orders",
            "model:stg_products",
        }

        # sync_edges to a reduced set converges (drops stg_products).
        be.sync_edges([
            DependencyEdge(from_="model:order_summary", to="model:stg_customers"),
            DependencyEdge(from_="model:order_summary", to="model:stg_orders"),
        ])
        summary = {r.id: r for r in be.list_entities()}["model:order_summary"]
        assert set(summary.upstreams) == {"model:stg_customers", "model:stg_orders"}

        # Full re-run is a no-op: no duplicate issues, no duplicate links.
        reg2 = be.register_entities(_EVAL_ENTITIES)
        assert reg2.created == []
        assert set(reg2.unchanged) == {e.id for e in _EVAL_ENTITIES}
        # Re-sync to the same reduced set -> still exactly two upstreams.
        be.sync_edges([
            DependencyEdge(from_="model:order_summary", to="model:stg_customers"),
            DependencyEdge(from_="model:order_summary", to="model:stg_orders"),
        ])
        records = be.list_entities()
        assert len([r for r in records if r.id == "model:order_summary"]) == 1
        summary = {r.id: r for r in records}["model:order_summary"]
        assert set(summary.upstreams) == {"model:stg_customers", "model:stg_orders"}


def test_eval_fixture_entities_exist_on_disk():
    # The charter fixture-target references real models; guard against drift.
    models = (
        Path(__file__).resolve().parents[5]
        / "fixtures"
        / "adev-migrations-eval"
        / "dbt_project"
        / "models"
    )
    names = {p.stem for p in models.rglob("*.sql")}
    assert {"stg_customers", "stg_orders", "stg_products", "order_summary"} <= names
    # Silence unused-import lint when the board-gated tests skip.
    assert shutil.which is not None
