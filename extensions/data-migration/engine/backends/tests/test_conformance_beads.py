"""Conformance + fixture round-trip for the beads adapter.

Runs the shared ``run_conformance`` suite (reused unchanged) against
``BeadsBackend`` built over a fresh ``FakeBr`` invoker per call, asserts the
factory resolves the real adapter, and exercises the charter-mandated
``adev-migrations-eval`` fixture round-trip (register -> list -> sync_edges ->
list) with a no-op re-run.

The suite needs NO real ``br``: every adapter is driven by an injected fake
invoker. A single optional smoke test shells the real ``br`` and is
``skipif``-guarded when ``br`` is not installed.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from .. import (
    BeadsBackend,
    DependencyEdge,
    EntityRecord,
    resolve_backend,
    run_conformance,
)
from ..roles import BackendAdapter
from .fake_br import FakeBr

# The eval fixture's entity set + its stg_* -> order_summary lineage (charter
# fixture-target). Mirrors the adev-native sibling's _EVAL_ENTITIES/_EVAL_EDGES.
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


def test_factory_resolves_real_beads_adapter():
    # The deferred slot is gone: beads resolves to a real adapter (no
    # NotImplementedError). A fake invoker is injected via config.
    be = resolve_backend({"backend": "beads", "invoker": FakeBr()})
    assert isinstance(be, BeadsBackend)
    assert isinstance(be, BackendAdapter)


def test_conformance_suite_passes_unchanged():
    # Each call returns a fresh adapter over a fresh fake -> isolated state.
    run_conformance(lambda: BeadsBackend(invoker=FakeBr()))


def test_eval_fixture_round_trip_and_noop_rerun():
    be = BeadsBackend(invoker=FakeBr())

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

    # Full re-run is a no-op: no duplicate epics, no duplicate deps.
    reg2 = be.register_entities(_EVAL_ENTITIES)
    assert reg2.created == []
    assert set(reg2.unchanged) == {e.id for e in _EVAL_ENTITIES}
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


@pytest.mark.skipif(shutil.which("br") is None, reason="br not installed")
def test_real_br_smoke():
    # Optional smoke test: when br is on PATH, the adapter constructs over the
    # real (default) invoker without error. The full role behavior is exercised
    # against the fake invoker above — this smoke only guards that selecting the
    # beads backend wires the real invoker. The concrete br subcommand grammar
    # is intentionally NOT asserted here (it is br-version-specific and out of
    # this spec's scope); the suite's correctness comes from the fake-driven
    # conformance run, which needs no real br.
    be = BeadsBackend()  # default real invoker — must construct
    assert be is not None
    be2 = resolve_backend({"backend": "beads"})
    assert isinstance(be2, BeadsBackend)
