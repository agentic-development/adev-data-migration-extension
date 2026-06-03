"""Fixture-target acceptance: bootstrap the ``adev-migrations-eval`` charter.

This is the charter-level non-negotiable contract (spec criterion 9): bootstrap
the vendored ``fixtures/adev-migrations-eval`` tree through the real
``run_bootstrap`` pipeline against an in-process ``FakeBackend`` registrar and
assert that

* the legacy->dbt entities register: ``stg_customers``, ``stg_orders``,
  ``stg_products`` (staging, ``transformation_pipeline``) and ``order_summary``
  (mart, ``transformation_pipeline``);
* the three ``stg_* -> order_summary`` ``depends_on`` edges register;
* ``dangling_upstreams`` is empty for the full set;
* a second ``run_bootstrap`` over the same backend is a no-op (idempotent).

The fake enumerate/lineage drivers read the real vendored fixture files (legacy
``config.yaml`` + the dbt model SQL); no network, cloud, or database is involved.
"""

from __future__ import annotations

from backends.fake import FakeBackend

import bootstrap
from fixtures.eval_charter_config import (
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


def test_fixture_target_registers_entities_edges_and_is_idempotent():
    cfg = bootstrap.resolve_config(eval_charter_config())
    backend = FakeBackend()

    summary = bootstrap.run_bootstrap(
        cfg,
        enumerate_driver=make_enumerate_driver(),
        lineage_driver=make_lineage_driver(),
        registrar=backend,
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


def test_fixture_target_rerun_is_a_noop():
    cfg = bootstrap.resolve_config(eval_charter_config())
    backend = FakeBackend()

    bootstrap.run_bootstrap(
        cfg,
        enumerate_driver=make_enumerate_driver(),
        lineage_driver=make_lineage_driver(),
        registrar=backend,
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
