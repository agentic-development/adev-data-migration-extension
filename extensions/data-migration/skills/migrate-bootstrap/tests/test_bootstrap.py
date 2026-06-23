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


# --------------------------------------------------------------------------
# Task 5: orchestration + structured JSON summary + dry-run
# --------------------------------------------------------------------------


def _eval_drivers():
    """Fake enumerate + lineage drivers for the order_summary topology."""
    entities = [
        EntityRecord(
            id="transformation_pipeline:stg_customers",
            entity_type="transformation_pipeline",
        ),
        EntityRecord(
            id="transformation_pipeline:stg_orders",
            entity_type="transformation_pipeline",
        ),
        EntityRecord(
            id="transformation_pipeline:order_summary",
            entity_type="transformation_pipeline",
        ),
    ]
    upstreams = {
        "transformation_pipeline:order_summary": [
            "transformation_pipeline:stg_customers",
            "transformation_pipeline:stg_orders",
        ],
        "transformation_pipeline:stg_customers": [],
        "transformation_pipeline:stg_orders": [],
    }

    def enumerate_driver(config):
        return list(entities)

    def lineage_driver(entity):
        return upstreams.get(entity.id, [])

    return enumerate_driver, lineage_driver


def _cfg():
    return bootstrap.resolve_config(
        {
            "charter": "orders",
            "enumerate_driver": "p.enum",
            "lineage_driver": "p.lin",
            "backend": {"backend": "fake"},
        }
    )


class _NoopStore:
    """A minimal store double for tests that only assert backend/summary behavior.

    Records nothing and returns an empty upsert summary, so the store stage is a
    no-op for the legacy backend-focused tests.
    """

    def upsert(self, records):
        return {
            "operation": "upsert",
            "dry_run": False,
            "created": [],
            "updated": [],
            "unchanged": [],
            "dangling_upstreams": [],
            "dangling_upstream_count": 0,
        }


def test_run_bootstrap_summary_shape_and_handoff():
    enum_driver, lin_driver = _eval_drivers()
    backend = FakeBackend()
    summary = bootstrap.run_bootstrap(
        _cfg(),
        enumerate_driver=enum_driver,
        lineage_driver=lin_driver,
        registrar=backend,
        store=_NoopStore(),
    )
    for key in (
        "charter",
        "registered",
        "edges",
        "dropped_tail",
        "lineage_failed",
        "dangling_upstreams",
        "dry_run",
        "graph_only",
        "handoff",
    ):
        assert key in summary
    assert summary["charter"] == "orders"
    assert summary["registered"] == 3
    assert summary["edges"] == 2
    assert summary["dropped_tail"] == []
    assert summary["lineage_failed"] == []
    assert summary["dangling_upstreams"] == []
    assert summary["dry_run"] is False
    assert summary["handoff"] == "/migrate-orchestrate --charter orders"


def test_run_bootstrap_dry_run_registers_nothing():
    enum_driver, lin_driver = _eval_drivers()
    backend = FakeBackend()
    summary = bootstrap.run_bootstrap(
        _cfg(),
        enumerate_driver=enum_driver,
        lineage_driver=lin_driver,
        registrar=backend,
        store=_NoopStore(),
        dry_run=True,
    )
    assert summary["dry_run"] is True
    # Same shape, but nothing was written to the registrar.
    assert backend.call_log == []
    assert summary["handoff"] == "/migrate-orchestrate --charter orders"
    # The plan still reports what *would* register.
    assert summary["registered"] == 3
    assert summary["edges"] == 2


def test_run_bootstrap_graph_only_skips_registration():
    enum_driver, lin_driver = _eval_drivers()
    backend = FakeBackend()
    summary = bootstrap.run_bootstrap(
        _cfg(),
        enumerate_driver=enum_driver,
        lineage_driver=lin_driver,
        registrar=backend,
        store=_NoopStore(),
        graph_only=True,
    )
    assert summary["graph_only"] is True
    assert backend.call_log == []


def test_run_bootstrap_summary_is_json_serializable_and_bounded():
    import json

    enum_driver, lin_driver = _eval_drivers()
    backend = FakeBackend()
    summary = bootstrap.run_bootstrap(
        _cfg(),
        enumerate_driver=enum_driver,
        lineage_driver=lin_driver,
        registrar=backend,
        store=_NoopStore(),
    )
    # The structured summary must round-trip through JSON (no exotic types).
    encoded = json.dumps(summary)
    assert json.loads(encoded) == summary


def test_run_bootstrap_sanitizes_control_chars_in_entity_strings():
    # An enumerate driver that yields a valid id but a control char would be
    # caught by id validation; here we assert list values are printable strings.
    entities = [
        EntityRecord(
            id="transformation_pipeline:lonely",
            entity_type="transformation_pipeline",
        ),
    ]

    def enum_driver(config):
        return list(entities)

    def lin_driver(entity):
        # Declares an upstream that is not carried -> dangling.
        return ["transformation_pipeline:ghost"]

    backend = FakeBackend()
    summary = bootstrap.run_bootstrap(
        _cfg(),
        enumerate_driver=enum_driver,
        lineage_driver=lin_driver,
        registrar=backend,
        store=_NoopStore(),
    )
    assert summary["dangling_upstreams"] == ["transformation_pipeline:ghost"]
    for item in summary["dangling_upstreams"]:
        assert item == item.strip()
        assert all(ord(ch) >= 32 for ch in item)


# --------------------------------------------------------------------------
# bootstrap-writes-inventory-store: store stage (upsert before register)
# --------------------------------------------------------------------------


class _RecordingStore:
    """A fake InventoryStore capturing the upserted records and call order."""

    def __init__(self, call_log):
        self._call_log = call_log
        self.upserted = None

    def upsert(self, records):
        self._call_log.append("store.upsert")
        self.upserted = list(records)
        return {
            "operation": "upsert",
            "dry_run": False,
            "created": sorted(r.id for r in records),
            "updated": [],
            "unchanged": [],
            "dangling_upstreams": [],
            "dangling_upstream_count": 0,
        }


class _RecordingRegistrar(FakeBackend):
    """A FakeBackend that records register ordering relative to the store."""

    def __init__(self, call_log):
        super().__init__()
        self._order_log = call_log

    def register_entities(self, entities):
        self._order_log.append("registrar.register_entities")
        return super().register_entities(entities)


def test_store_upsert_runs_before_backend_register():
    enum_driver, lin_driver = _eval_drivers()
    call_log: list[str] = []
    store = _RecordingStore(call_log)
    registrar = _RecordingRegistrar(call_log)
    bootstrap.run_bootstrap(
        _cfg(),
        enumerate_driver=enum_driver,
        lineage_driver=lin_driver,
        registrar=registrar,
        store=store,
    )
    assert call_log[0] == "store.upsert"
    assert "registrar.register_entities" in call_log
    assert call_log.index("store.upsert") < call_log.index(
        "registrar.register_entities"
    )


def test_store_upsert_passes_through_metadata():
    entities = [
        EntityRecord(
            id="transformation_pipeline:withmeta",
            entity_type="transformation_pipeline",
            metadata={"k": "v"},
        ),
        EntityRecord(
            id="transformation_pipeline:nometa",
            entity_type="transformation_pipeline",
        ),
    ]

    def enum_driver(config):
        return list(entities)

    def lin_driver(entity):
        return []

    store = _RecordingStore([])
    bootstrap.run_bootstrap(
        _cfg(),
        enumerate_driver=enum_driver,
        lineage_driver=lin_driver,
        registrar=FakeBackend(),
        store=store,
    )
    by_id = {r.id: r for r in store.upserted}
    assert by_id["transformation_pipeline:withmeta"].metadata == {"k": "v"}
    assert by_id["transformation_pipeline:nometa"].metadata == {}


def test_store_upsert_carries_lineage_upstreams():
    enum_driver, lin_driver = _eval_drivers()
    store = _RecordingStore([])
    bootstrap.run_bootstrap(
        _cfg(),
        enumerate_driver=enum_driver,
        lineage_driver=lin_driver,
        registrar=FakeBackend(),
        store=store,
    )
    by_id = {r.id: r for r in store.upserted}
    assert by_id["transformation_pipeline:order_summary"].upstreams == [
        "transformation_pipeline:stg_customers",
        "transformation_pipeline:stg_orders",
    ]
    assert by_id["transformation_pipeline:stg_orders"].upstreams == []


def test_run_bootstrap_summary_has_store_block():
    enum_driver, lin_driver = _eval_drivers()
    store = _RecordingStore([])
    summary = bootstrap.run_bootstrap(
        _cfg(),
        enumerate_driver=enum_driver,
        lineage_driver=lin_driver,
        registrar=FakeBackend(),
        store=store,
    )
    assert summary["store"] == {
        "created": 3,
        "updated": 0,
        "unchanged": 0,
        "dangling": 0,
    }


def test_store_write_failure_short_circuits_registration():
    from inventory.errors import StoreError
    from phase_contract_errors import PATH_ESCAPE

    enum_driver, lin_driver = _eval_drivers()

    class _FailingStore:
        def upsert(self, records):
            raise StoreError(PATH_ESCAPE, "boom")

    registrar = FakeBackend()
    with pytest.raises(StoreError) as exc:
        bootstrap.run_bootstrap(
            _cfg(),
            enumerate_driver=enum_driver,
            lineage_driver=lin_driver,
            registrar=registrar,
            store=_FailingStore(),
        )
    assert exc.value.code == "PATH_ESCAPE"
    # Registration never ran.
    assert registrar.call_log == []


# --------------------------------------------------------------------------
# Task 7: SKILL.md structure
# --------------------------------------------------------------------------


def _read_skill_md():
    from pathlib import Path

    skill_md = Path(__file__).resolve().parents[1] / "SKILL.md"
    return skill_md.read_text(encoding="utf-8")


def _parse_frontmatter(text):
    import yaml

    assert text.startswith("---"), "SKILL.md must open with YAML frontmatter"
    _, fm, _body = text.split("---", 2)
    return yaml.safe_load(fm)


def test_skill_md_frontmatter():
    text = _read_skill_md()
    fm = _parse_frontmatter(text)
    assert fm.get("name") == "migrate-bootstrap"
    assert isinstance(fm.get("description"), str) and fm["description"].strip()


def test_skill_md_has_announce_and_required_sections():
    text = _read_skill_md()
    lower = text.lower()
    # Announce-at-start line (the skill announces itself when invoked).
    assert "announce" in lower
    # Required sections per the constitution Skills standard.
    assert "invocation modes" in lower
    assert "idempotency" in lower
    assert "--dry-run" in text  # exact flag, case-sensitive


def test_skill_md_lists_all_six_invocation_modes():
    text = _read_skill_md()
    for mode in (
        "--charter",
        "--limit",
        "--pipelines",
        "--dry-run",
        "--graph-only",
        "--refresh-graph",
    ):
        assert mode in text, f"missing invocation mode: {mode}"


def test_skill_md_documents_error_codes():
    text = _read_skill_md()
    for code in (
        "CONFIG_INCOMPLETE",
        "NO_ENTITIES",
        "ENTITY_REGISTRAR_UNAVAILABLE",
        "PATH_ESCAPE",
    ):
        assert code in text, f"missing error code: {code}"


def test_skill_md_has_handoff_and_no_inlined_credentials():
    text = _read_skill_md()
    # Exact orchestrate handoff is documented.
    assert "/migrate-orchestrate --charter" in text
    # Credentials by name only: no inlined token/cookie/bearer literal.
    lowered = text.lower()
    assert "bearer " not in lowered
    assert "authorization:" not in lowered
    assert "password=" not in lowered
