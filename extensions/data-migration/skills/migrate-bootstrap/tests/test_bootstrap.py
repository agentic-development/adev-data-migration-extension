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
