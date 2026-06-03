"""Unit tests for the migrate-bootstrap helper (`bootstrap.py`).

These tests exercise the deterministic orchestration logic the SKILL.md CLI
surface relies on: charter-config resolution, registrar wiring, enumerate +
subset scoping, lineage partial-continue + dangling detection, idempotent
register, dry-run safety, graph-only, and the structured JSON summary shape.

Driver dispatch is always an injected callable — no enumeration or lineage
logic is implemented inline (constitution Principle 1, delegation-only). The
registrar is the in-memory ``FakeBackend`` (engine backends package).
"""

from __future__ import annotations

import pytest

from backends.fake import FakeBackend
from backends.types import EntityRecord

import bootstrap


# --------------------------------------------------------------------------
# Task 1: charter-config resolution + registrar wiring
# --------------------------------------------------------------------------


def _full_charter_cfg(backend="fake"):
    return {
        "charter": "demo",
        "enumerate_driver": "proj.enumerate",
        "lineage_driver": "proj.lineage",
        "backend": {"backend": backend},
    }


def test_resolve_config_normalizes_full_config():
    cfg = bootstrap.resolve_config(_full_charter_cfg())
    assert isinstance(cfg, bootstrap.BootstrapConfig)
    assert cfg.charter == "demo"
    assert cfg.enumerate_driver == "proj.enumerate"
    assert cfg.lineage_driver == "proj.lineage"
    assert cfg.backend == {"backend": "fake"}


@pytest.mark.parametrize(
    "missing_key",
    ["charter", "enumerate_driver", "lineage_driver", "backend"],
)
def test_resolve_config_missing_key_raises_config_incomplete(missing_key):
    cfg = _full_charter_cfg()
    del cfg[missing_key]
    with pytest.raises(bootstrap.ConfigIncomplete) as exc:
        bootstrap.resolve_config(cfg)
    assert exc.value.code == "CONFIG_INCOMPLETE"
    assert exc.value.exit_code == 2
    # The named missing key is surfaced (fail visibly).
    assert missing_key in str(exc.value)


def test_resolve_registrar_returns_entity_registrar():
    cfg = bootstrap.resolve_config(_full_charter_cfg())
    registrar = bootstrap.resolve_registrar(cfg)
    # FakeBackend satisfies the EntityRegistrar protocol.
    assert hasattr(registrar, "register_entities")
    assert hasattr(registrar, "create_edges")


def test_resolve_registrar_unavailable_raises_named_error():
    cfg = bootstrap.resolve_config(_full_charter_cfg())

    class _NotARegistrar:
        """A backend with no registrar role."""

    with pytest.raises(bootstrap.EntityRegistrarUnavailable) as exc:
        bootstrap.resolve_registrar(cfg, _resolve=lambda _c: _NotARegistrar())
    assert exc.value.code == "ENTITY_REGISTRAR_UNAVAILABLE"
    assert exc.value.exit_code == 2


# --------------------------------------------------------------------------
# Task 2: enumerate stage + subset scoping (dropped_tail)
# --------------------------------------------------------------------------


def _unsorted_driver():
    """An injected enumerate driver returning candidates out of id order."""

    def _driver(config):
        return [
            EntityRecord(id="transformation_pipeline:zeta", entity_type="transformation_pipeline"),
            EntityRecord(id="ingestion_pipeline:alpha", entity_type="ingestion_pipeline"),
            EntityRecord(id="transformation_pipeline:mid", entity_type="transformation_pipeline"),
        ]

    return _driver


def test_enumerate_stable_sorts_by_id():
    cfg = bootstrap.resolve_config(_full_charter_cfg())
    scope = bootstrap.enumerate_candidates(cfg, _unsorted_driver())
    assert [e.id for e in scope.carried] == [
        "ingestion_pipeline:alpha",
        "transformation_pipeline:mid",
        "transformation_pipeline:zeta",
    ]
    assert scope.dropped_tail == []


def test_enumerate_empty_raises_no_entities():
    cfg = bootstrap.resolve_config(_full_charter_cfg())
    with pytest.raises(bootstrap.NoEntities) as exc:
        bootstrap.enumerate_candidates(cfg, lambda config: [])
    assert exc.value.code == "NO_ENTITIES"
    assert exc.value.exit_code == 2
    # Echoes the charter that was searched (fail visibly).
    assert "demo" in str(exc.value)


def test_enumerate_limit_records_dropped_tail():
    cfg = bootstrap.resolve_config(_full_charter_cfg())
    scope = bootstrap.enumerate_candidates(cfg, _unsorted_driver(), limit=1)
    assert [e.id for e in scope.carried] == ["ingestion_pipeline:alpha"]
    # The tail is recorded (by id), never silently truncated.
    assert scope.dropped_tail == [
        "transformation_pipeline:mid",
        "transformation_pipeline:zeta",
    ]


def test_enumerate_pipelines_filters_to_named_slugs():
    cfg = bootstrap.resolve_config(_full_charter_cfg())
    scope = bootstrap.enumerate_candidates(
        cfg, _unsorted_driver(), pipelines=["alpha", "zeta"]
    )
    assert {e.id for e in scope.carried} == {
        "ingestion_pipeline:alpha",
        "transformation_pipeline:zeta",
    }
    # The non-selected candidate is the dropped tail.
    assert scope.dropped_tail == ["transformation_pipeline:mid"]
    assert scope.missing_pipelines == []


def test_enumerate_pipelines_records_unmatched_requested_slugs():
    cfg = bootstrap.resolve_config(_full_charter_cfg())
    scope = bootstrap.enumerate_candidates(
        cfg, _unsorted_driver(), pipelines=["alpha", "ghost"]
    )
    assert {e.id for e in scope.carried} == {"ingestion_pipeline:alpha"}
    # A requested slug with no matching candidate is surfaced, never silent.
    assert scope.missing_pipelines == ["ghost"]


def test_enumerate_rejects_malformed_id_from_driver():
    cfg = bootstrap.resolve_config(_full_charter_cfg())

    def _bad_driver(config):
        return [EntityRecord(id="NOT A VALID ID", entity_type="x")]

    with pytest.raises(Exception):
        bootstrap.enumerate_candidates(cfg, _bad_driver)


# --------------------------------------------------------------------------
# Task 3: lineage partial-continue + dangling detection
# --------------------------------------------------------------------------


def _scope_with(ids):
    scope = bootstrap.EntityScope()
    scope.carried = [
        EntityRecord(id=i, entity_type=i.split(":", 1)[0]) for i in ids
    ]
    return scope


def test_derive_lineage_builds_edges_and_upstreams():
    scope = _scope_with(
        [
            "transformation_pipeline:order_summary",
            "transformation_pipeline:stg_customers",
            "transformation_pipeline:stg_orders",
        ]
    )

    # order_summary depends on the two staging models; the staging models have
    # no upstreams. depends_on: from_=downstream, to=upstream.
    upstreams = {
        "transformation_pipeline:order_summary": [
            "transformation_pipeline:stg_customers",
            "transformation_pipeline:stg_orders",
        ],
        "transformation_pipeline:stg_customers": [],
        "transformation_pipeline:stg_orders": [],
    }

    def _driver(entity):
        return upstreams[entity.id]

    result = bootstrap.derive_lineage(scope, _driver)
    assert result.lineage_failed == []
    assert result.upstreams_by_id["transformation_pipeline:order_summary"] == [
        "transformation_pipeline:stg_customers",
        "transformation_pipeline:stg_orders",
    ]
    assert (
        bootstrap.DependencyEdge(
            from_="transformation_pipeline:order_summary",
            to="transformation_pipeline:stg_customers",
        )
        in result.edges
    )
    assert (
        bootstrap.DependencyEdge(
            from_="transformation_pipeline:order_summary",
            to="transformation_pipeline:stg_orders",
        )
        in result.edges
    )


def test_derive_lineage_partial_continue_records_failure():
    scope = _scope_with(
        [
            "transformation_pipeline:good",
            "transformation_pipeline:bad",
            "transformation_pipeline:also_good",
        ]
    )

    def _driver(entity):
        if entity.id == "transformation_pipeline:bad":
            raise RuntimeError("lineage driver blew up")
        return []

    result = bootstrap.derive_lineage(scope, _driver)
    # The failing candidate is recorded and the run continues with the rest.
    assert result.lineage_failed == ["transformation_pipeline:bad"]
    assert "transformation_pipeline:good" in result.upstreams_by_id
    assert "transformation_pipeline:also_good" in result.upstreams_by_id


def test_detect_dangling_records_absent_upstream():
    # order_summary is carried but its stg_products upstream was not enumerated.
    scope = _scope_with(["transformation_pipeline:order_summary"])
    edges = [
        bootstrap.DependencyEdge(
            from_="transformation_pipeline:order_summary",
            to="transformation_pipeline:stg_products",
        )
    ]
    dangling = bootstrap.detect_dangling(scope, edges)
    assert dangling == ["transformation_pipeline:stg_products"]


def test_detect_dangling_empty_when_all_upstreams_present():
    scope = _scope_with(
        [
            "transformation_pipeline:order_summary",
            "transformation_pipeline:stg_orders",
        ]
    )
    edges = [
        bootstrap.DependencyEdge(
            from_="transformation_pipeline:order_summary",
            to="transformation_pipeline:stg_orders",
        )
    ]
    assert bootstrap.detect_dangling(scope, edges) == []


# --------------------------------------------------------------------------
# Task 4: inventory write + idempotent register (graph-only)
# --------------------------------------------------------------------------


def _lineage_for(scope, upstreams):
    """Build a LineageResult for a scope from an {id: [upstream ids]} map."""

    def _driver(entity):
        return upstreams.get(entity.id, [])

    return bootstrap.derive_lineage(scope, _driver)


def test_write_inventory_returns_plain_records():
    scope = _scope_with(
        [
            "transformation_pipeline:order_summary",
            "transformation_pipeline:stg_orders",
        ]
    )
    lineage = _lineage_for(
        scope,
        {
            "transformation_pipeline:order_summary": [
                "transformation_pipeline:stg_orders"
            ]
        },
    )
    records = bootstrap.write_inventory(scope, lineage)
    by_id = {r["id"]: r for r in records}
    assert by_id["transformation_pipeline:order_summary"]["entity_type"] == (
        "transformation_pipeline"
    )
    assert by_id["transformation_pipeline:order_summary"]["upstreams"] == [
        "transformation_pipeline:stg_orders"
    ]
    assert by_id["transformation_pipeline:stg_orders"]["upstreams"] == []


def test_register_writes_entities_and_edges():
    backend = FakeBackend()
    scope = _scope_with(
        [
            "transformation_pipeline:order_summary",
            "transformation_pipeline:stg_orders",
        ]
    )
    lineage = _lineage_for(
        scope,
        {
            "transformation_pipeline:order_summary": [
                "transformation_pipeline:stg_orders"
            ]
        },
    )
    reg, edge = bootstrap.register(backend, scope, lineage)
    assert set(reg.created) == {
        "transformation_pipeline:order_summary",
        "transformation_pipeline:stg_orders",
    }
    assert len(edge.created) == 1
    assert edge.created[0] == bootstrap.DependencyEdge(
        from_="transformation_pipeline:order_summary",
        to="transformation_pipeline:stg_orders",
    )


def test_register_is_idempotent_on_rerun():
    backend = FakeBackend()
    scope = _scope_with(
        [
            "transformation_pipeline:order_summary",
            "transformation_pipeline:stg_orders",
        ]
    )
    lineage = _lineage_for(
        scope,
        {
            "transformation_pipeline:order_summary": [
                "transformation_pipeline:stg_orders"
            ]
        },
    )
    bootstrap.register(backend, scope, lineage)
    reg2, edge2 = bootstrap.register(backend, scope, lineage)
    # Second run over unchanged inputs creates nothing (idempotent).
    assert reg2.created == []
    assert edge2.created == []
    assert len(reg2.unchanged) == 2
    assert len(edge2.unchanged) == 1


def test_register_graph_only_skips_backend():
    backend = FakeBackend()
    scope = _scope_with(["transformation_pipeline:stg_orders"])
    lineage = _lineage_for(scope, {})
    reg, edge = bootstrap.register(backend, scope, lineage, graph_only=True)
    # graph-only short-circuits before any registrar call.
    assert reg is None
    assert edge is None
    assert backend.call_log == []
