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
