"""Fixture-target acceptance: bootstrap the ``adev-migrations-eval`` charter.

This is the charter-level non-negotiable contract (spec criterion 9): bootstrap
the vendored ``fixtures/adev-migrations-eval`` tree through the real
``run_bootstrap`` pipeline against an in-process ``FakeBackend`` registrar plus a
real ``InventoryStore`` (the source of truth) and assert that

* the legacy->dbt entities register: ``stg_customers``, ``stg_orders``,
  ``stg_products`` (staging, ``transformation_pipeline``) and ``order_summary``
  (mart, ``transformation_pipeline``);
* the three ``stg_* -> order_summary`` ``depends_on`` edges register;
* ``dangling_upstreams`` is empty for the full set;
* a second ``run_bootstrap`` over the same backend is a no-op (idempotent);
* the inventory store (``inventory.jsonl``) is populated with all four entities
  (source of truth), is subset-safe under ``--pipelines``, and is byte-stable on
  a re-run (the store outranks the backend projection — Principle 3).

The fake enumerate/lineage drivers read the real vendored fixture files (legacy
``config.yaml`` + the dbt model SQL); no network, cloud, or database is involved.
"""

from __future__ import annotations

import json

from backends.fake import FakeBackend
from inventory.store import InventoryStore

import bootstrap
from eval_charter_config import (
    eval_charter_config,
    make_enumerate_driver,
    make_lineage_driver,
)

_STAGING = {
    "transformation_pipeline:stg_customers",
    "transformation_pipeline:stg_orders",
    "transformation_pipeline:stg_products",
}
_MART = "transformation_pipeline:order_summary"
_ALL_IDS = _STAGING | {_MART}


def _store(tmp_path, *, dry_run=False):
    return InventoryStore(
        project_root=tmp_path, store_dir="inventory", dry_run=dry_run
    )


def _jsonl_ids(tmp_path):
    jsonl = tmp_path / "inventory" / "inventory.jsonl"
    return {
        json.loads(line)["id"]
        for line in jsonl.read_text().splitlines()
        if line
    }


def test_fixture_target_registers_entities_edges_and_is_idempotent(tmp_path):
    cfg = bootstrap.resolve_config(eval_charter_config())
    backend = FakeBackend()

    summary = bootstrap.run_bootstrap(
        cfg,
        enumerate_driver=make_enumerate_driver(),
        lineage_driver=make_lineage_driver(),
        registrar=backend,
        store=_store(tmp_path),
    )

    # All four legacy->dbt entities registered.
    registered_ids = {e.id for e in backend.list_entities()}
    assert _STAGING <= registered_ids
    assert _MART in registered_ids
    assert summary["registered"] == 4

    # The three stg_* -> order_summary depends_on edges registered.
    edges = backend.edges()
    for stg in _STAGING:
        assert bootstrap.DependencyEdge(from_=_MART, to=stg) in edges
    assert summary["edges"] == 3

    # No dangling upstreams for the full set.
    assert summary["dangling_upstreams"] == []
    assert summary["lineage_failed"] == []
    assert summary["handoff"] == (
        "/migrate-orchestrate --charter adev-migrations-eval"
    )

    # The inventory store (source of truth) holds all four entities, created.
    assert _jsonl_ids(tmp_path) == _ALL_IDS
    assert summary["store"]["created"] == 4
    assert summary["store"]["updated"] == 0


def test_fixture_target_rerun_is_a_noop(tmp_path):
    cfg = bootstrap.resolve_config(eval_charter_config())
    backend = FakeBackend()

    bootstrap.run_bootstrap(
        cfg,
        enumerate_driver=make_enumerate_driver(),
        lineage_driver=make_lineage_driver(),
        registrar=backend,
        store=_store(tmp_path),
    )
    entities_after_first = {e.id for e in backend.list_entities()}
    edges_after_first = backend.edges()

    # Re-run over the same backend: zero new entities/edges.
    reg, edge = bootstrap.register(
        backend,
        bootstrap.enumerate_candidates(cfg, make_enumerate_driver()),
        bootstrap.derive_lineage(
            bootstrap.enumerate_candidates(cfg, make_enumerate_driver()),
            make_lineage_driver(),
        ),
    )
    assert reg.created == []
    assert edge.created == []
    assert {e.id for e in backend.list_entities()} == entities_after_first
    assert backend.edges() == edges_after_first


def test_fixture_target_store_is_byte_stable_on_rerun(tmp_path):
    cfg = bootstrap.resolve_config(eval_charter_config())
    jsonl = tmp_path / "inventory" / "inventory.jsonl"

    bootstrap.run_bootstrap(
        cfg,
        enumerate_driver=make_enumerate_driver(),
        lineage_driver=make_lineage_driver(),
        registrar=FakeBackend(),
        store=_store(tmp_path),
    )
    first = jsonl.read_bytes()

    # A second full run over the same store: byte-identical JSONL, all unchanged.
    summary2 = bootstrap.run_bootstrap(
        cfg,
        enumerate_driver=make_enumerate_driver(),
        lineage_driver=make_lineage_driver(),
        registrar=FakeBackend(),
        store=_store(tmp_path),
    )
    assert jsonl.read_bytes() == first  # byte-stable
    assert summary2["store"]["unchanged"] == 4
    assert summary2["store"]["created"] == 0


def test_fixture_target_subset_preserves_the_rest(tmp_path):
    cfg = bootstrap.resolve_config(eval_charter_config())

    # Seed the store with the full set.
    bootstrap.run_bootstrap(
        cfg,
        enumerate_driver=make_enumerate_driver(),
        lineage_driver=make_lineage_driver(),
        registrar=FakeBackend(),
        store=_store(tmp_path),
    )
    assert _jsonl_ids(tmp_path) == _ALL_IDS

    # Re-run carrying only a subset (the mart). The store keeps the rest.
    summary = bootstrap.run_bootstrap(
        cfg,
        enumerate_driver=make_enumerate_driver(),
        lineage_driver=make_lineage_driver(),
        registrar=FakeBackend(),
        store=_store(tmp_path),
        pipelines=["order_summary"],
    )
    # Every entity still present (subset-safety: non-carried preserved).
    assert _jsonl_ids(tmp_path) == _ALL_IDS
    # Only the carried mart was touched; it is unchanged (same record).
    assert summary["store"]["unchanged"] == 1
    assert summary["store"]["created"] == 0
