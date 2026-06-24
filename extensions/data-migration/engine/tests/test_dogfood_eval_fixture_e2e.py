"""End-to-end DOGFOOD test over the REAL ``adev-migrations-eval`` fixture.

This proves the full inventory chain works on genuine fixture data (constitution
"Adding tests and fixtures") — it does NOT hardcode the entity set. The entities are
*derived from the fixture files themselves* so the chain is exercised against real,
parsed input:

* ``legacy/config.yaml`` ``sources:`` map (customers, orders, products) ->
  ``ingestion_pipeline:<name>`` entities, no upstreams;
* ``dbt_project/models/**/*.sql`` -> one ``transformation_pipeline:<model>`` per model,
  with upstreams derived from ``ref('X')`` calls (-> ``transformation_pipeline:X``) and
  each ``stg_<name>`` staging model mapped to its ``ingestion_pipeline:<name>`` source.

Those parses become the fixture's project ``enumerate``/``lineage`` drivers (the
injected callables the bootstrap pipeline dispatches — delegation-only, Principle 1).

The chain under test, end to end:

  1. ``run_bootstrap`` with the fixture-derived drivers + a fake ``EntityRegistrar`` and a
     real ``InventoryStore`` rooted at ``tmp_path`` -> canonical ``inventory.jsonl`` is
     populated with the derived entities + upstreams.
  2. an ``InventoryStoreSource`` over that store driving the engine frontier
     (``compute_ready`` via ``phase_ready`` against the real
     ``contracts/migration-phases.yaml``) -> the initial ready set is exactly the three
     ingestion pipelines; the transformations are blocked on their upstreams.
  3. the READ CLI (``inventory.query_cli``): ``ready`` / ``deps`` / ``show``.
  4. the WRITE CLI (``inventory.write_cli``): ``set-metadata`` round-trip, ``add-dep``,
     and a cycle-creating ``add-dep`` rejected with ``DEPENDENCY_CYCLE``.

Every store touch routes through the ``InventoryStore`` API / the CLIs — this test never
opens ``inventory.db`` or parses ``inventory.jsonl`` directly, so the access-surface
guard (``test_inventory_access_surface_guard``) is not tripped by it. All writes target
``tmp_path`` (never the committed fixture).

Skips cleanly when the fixture submodule is not checked out (gates on
``legacy/config.yaml``), mirroring ``test_inventory_fixture_target.py``.
"""

from __future__ import annotations

import io
import json
import re
from contextlib import redirect_stdout
from pathlib import Path

import pytest
import yaml

import bootstrap  # migrate-bootstrap helper (on the pytest pythonpath)
import dependency_graph as dg
from backends.fake import FakeBackend
from backends.types import EntityRecord
from inventory import query_cli, write_cli
from inventory.source import InventoryStoreSource
from inventory.store import InventoryStore
from phase_contract import load_contract

REPO_ROOT = Path(__file__).resolve().parents[4]
EXT_ROOT = REPO_ROOT / "extensions" / "data-migration"
FIXTURE_ROOT = REPO_ROOT / "fixtures" / "adev-migrations-eval"
CONFIG_YAML = FIXTURE_ROOT / "legacy" / "config.yaml"
MODELS_DIR = FIXTURE_ROOT / "dbt_project" / "models"

STORE_DIR = "inventory"

# Skip the whole module if the fixture submodule is absent (not checked out), gating on
# the same artifact the task derives entities from.
pytestmark = pytest.mark.skipif(
    not CONFIG_YAML.exists(),
    reason="adev-migrations-eval fixture submodule not checked out",
)

_REF_RE = re.compile(r"ref\(\s*['\"]([A-Za-z0-9_]+)['\"]\s*\)")


# ---------------------------------------------------------------------------
# Fixture parse -> entity set + project drivers (NOT hardcoded).
# ---------------------------------------------------------------------------


def _parse_sources():
    """``ingestion_pipeline:<name>`` for every source in ``legacy/config.yaml``."""
    cfg = yaml.safe_load(CONFIG_YAML.read_text(encoding="utf-8"))
    return [f"ingestion_pipeline:{name}" for name in cfg.get("sources", {})]


def _parse_models():
    """Map every dbt model to its ``transformation_pipeline:<model>`` id + upstreams.

    Upstreams: every ``ref('X')`` -> ``transformation_pipeline:X``; additionally a
    ``stg_<name>`` staging model gains its ``ingestion_pipeline:<name>`` source upstream
    (the staging model ingests that legacy source).
    """
    upstreams_by_id: dict[str, list[str]] = {}
    for sql_path in sorted(MODELS_DIR.rglob("*.sql")):
        model = sql_path.stem
        entity_id = f"transformation_pipeline:{model}"
        ups: list[str] = []
        for ref in _REF_RE.findall(sql_path.read_text(encoding="utf-8")):
            ups.append(f"transformation_pipeline:{ref}")
        if model.startswith("stg_"):
            source = model[len("stg_"):]
            ups.append(f"ingestion_pipeline:{source}")
        # Stable, de-duplicated upstream order for a deterministic inventory.
        upstreams_by_id[entity_id] = sorted(dict.fromkeys(ups))
    return upstreams_by_id


def _derive_topology():
    """Return ``(entities, upstreams_by_id)`` derived from the real fixture files."""
    sources = _parse_sources()
    models = _parse_models()

    upstreams_by_id: dict[str, list[str]] = {s: [] for s in sources}
    upstreams_by_id.update(models)

    entities: list[EntityRecord] = []
    for s in sources:
        entities.append(EntityRecord(id=s, entity_type="ingestion_pipeline"))
    for model_id in models:
        entities.append(
            EntityRecord(id=model_id, entity_type="transformation_pipeline")
        )
    return entities, upstreams_by_id


def _drivers():
    """Build the fixture's enumerate + lineage drivers from the parsed topology."""
    entities, upstreams_by_id = _derive_topology()

    def enumerate_driver(config):  # noqa: ARG001 - signature is (BootstrapConfig)
        return list(entities)

    def lineage_driver(entity):
        return list(upstreams_by_id.get(entity.id, []))

    return enumerate_driver, lineage_driver, upstreams_by_id


def _cfg():
    return bootstrap.resolve_config(
        {
            "charter": "eval",
            "enumerate_driver": "fixture.enumerate",
            "lineage_driver": "fixture.lineage",
            "backend": {"backend": "fake"},
        }
    )


def _bootstrap_into(tmp_path):
    """Run the full bootstrap chain into a store rooted at ``tmp_path``.

    Returns ``(summary, registrar, upstreams_by_id)``.
    """
    enum_driver, lin_driver, upstreams_by_id = _drivers()
    registrar = FakeBackend()
    store = InventoryStore(project_root=tmp_path, store_dir=STORE_DIR)
    summary = bootstrap.run_bootstrap(
        _cfg(),
        enumerate_driver=enum_driver,
        lineage_driver=lin_driver,
        registrar=registrar,
        store=store,
    )
    return summary, registrar, upstreams_by_id


def _run_cli(main_fn, argv):
    """Run a CLI ``main`` capturing stdout; return ``(exit_code, parsed_json|None)``."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main_fn(argv)
    out = buf.getvalue().strip()
    parsed = json.loads(out) if out else None
    return code, parsed


_EXPECTED_INGESTION = {
    "ingestion_pipeline:customers",
    "ingestion_pipeline:orders",
    "ingestion_pipeline:products",
}
_ORDER_SUMMARY = "transformation_pipeline:order_summary"


# ---------------------------------------------------------------------------
# Step 0: the fixture parse is real and matches the known fixture topology.
# ---------------------------------------------------------------------------


def test_fixture_parse_derives_expected_topology():
    entities, upstreams_by_id = _derive_topology()
    ids = {e.id for e in entities}
    # Three ingestion sources from config.yaml.
    assert _EXPECTED_INGESTION <= ids
    # The four dbt models.
    assert {
        "transformation_pipeline:stg_customers",
        "transformation_pipeline:stg_orders",
        "transformation_pipeline:stg_products",
        _ORDER_SUMMARY,
    } <= ids
    # Staging maps to its ingestion source by name.
    assert upstreams_by_id["transformation_pipeline:stg_customers"] == [
        "ingestion_pipeline:customers"
    ]
    # order_summary refs stg_customers + stg_orders.
    assert upstreams_by_id[_ORDER_SUMMARY] == [
        "transformation_pipeline:stg_customers",
        "transformation_pipeline:stg_orders",
    ]
    # Ingestion sources are leaves.
    for s in _EXPECTED_INGESTION:
        assert upstreams_by_id[s] == []


# ---------------------------------------------------------------------------
# Step 1: bootstrap populates the canonical inventory store.
# ---------------------------------------------------------------------------


def test_bootstrap_populates_canonical_inventory(tmp_path):
    summary, registrar, upstreams_by_id = _bootstrap_into(tmp_path)

    # The store wrote every derived entity (3 ingestion + 4 transformation).
    assert summary["registered"] == 7
    assert summary["dangling_upstreams"] == []  # the derived topology is closed

    # Read back through the store API (never parse inventory.jsonl directly).
    store = InventoryStore(project_root=tmp_path, store_dir=STORE_DIR)
    records = {r.id: r for r in store.read()}
    assert set(records) == set(upstreams_by_id)
    assert records[_ORDER_SUMMARY].upstreams == [
        "transformation_pipeline:stg_customers",
        "transformation_pipeline:stg_orders",
    ]
    for s in _EXPECTED_INGESTION:
        assert records[s].upstreams == []

    # The canonical JSONL file exists (the committed-truth artifact), under tmp_path.
    assert (tmp_path / STORE_DIR / "inventory.jsonl").exists()

    # The registrar (downstream projection) received the same entities. The
    # register call is logged with the registered id list.
    registered = set()
    for method, payload in registrar.call_log:
        if method == "register_entities":
            registered.update(payload)
    assert registered == set(upstreams_by_id)


# ---------------------------------------------------------------------------
# Step 2: the engine frontier over the store-backed source.
# ---------------------------------------------------------------------------


def test_frontier_ready_set_is_exactly_the_ingestion_pipelines(tmp_path):
    _bootstrap_into(tmp_path)

    contract = load_contract(EXT_ROOT, "contracts/migration-phases.yaml")
    gate_phase = contract["dependencies"]["default_required_upstream_phase"]
    source = InventoryStoreSource(tmp_path, STORE_DIR)
    log_dir = tmp_path / "lifecycle-state"
    log_dir.mkdir(parents=True, exist_ok=True)

    frontier = dg.compute_ready(contract, source, tmp_path, str(log_dir), gate_phase)
    ready_ids = {row["entity"] for row in frontier}

    # No transitions stamped yet: ready set is exactly the three leaf ingestion
    # pipelines (next phase ENUMERATE); every transformation is blocked upstream.
    assert ready_ids == _EXPECTED_INGESTION
    for row in frontier:
        assert row["next_phase"] == "ENUMERATE"

    # The transformations are held out of the frontier (upstream not yet at VERIFY).
    blocked = dg.compute_blocked(contract, source, tmp_path, str(log_dir), gate_phase)
    unr = {r["entity"]: r for r in blocked["upstream_not_ready"]}
    assert _ORDER_SUMMARY in unr
    assert set(unr[_ORDER_SUMMARY]["blocking_upstreams"]) == {
        "transformation_pipeline:stg_customers",
        "transformation_pipeline:stg_orders",
    }
    # stg_* models are blocked on their ingestion source.
    assert "transformation_pipeline:stg_customers" in unr
    assert unr["transformation_pipeline:stg_customers"]["blocking_upstreams"] == [
        "ingestion_pipeline:customers"
    ]


# ---------------------------------------------------------------------------
# Step 3: the READ CLI verbs.
# ---------------------------------------------------------------------------


def test_read_cli_ready_deps_show(tmp_path):
    _bootstrap_into(tmp_path)
    common = ["--project-root", str(tmp_path), "--store-dir", STORE_DIR]

    # ``ready`` — topological readiness (entities whose upstreams are all resolved).
    # The three ingestion leaves are topologically ready.
    code, result = _run_cli(query_cli.main, ["ready", *common])
    assert code == 0
    assert _EXPECTED_INGESTION <= set(result["ready"])

    # ``deps`` — order_summary's declared upstreams are the two staging models.
    code, result = _run_cli(query_cli.main, ["deps", _ORDER_SUMMARY, *common])
    assert code == 0
    assert result["deps"] == [
        "transformation_pipeline:stg_customers",
        "transformation_pipeline:stg_orders",
    ]

    # ``show`` — full record view for one ingestion leaf.
    code, result = _run_cli(
        query_cli.main, ["show", "ingestion_pipeline:customers", *common]
    )
    assert code == 0
    assert result["id"] == "ingestion_pipeline:customers"
    assert result["entity_type"] == "ingestion_pipeline"
    assert result["upstreams"] == []


# ---------------------------------------------------------------------------
# Step 4: the WRITE CLI surface (metadata round-trip, add-dep, cycle reject).
# ---------------------------------------------------------------------------


def test_write_cli_set_metadata_round_trips(tmp_path):
    _bootstrap_into(tmp_path)
    common = ["--project-root", str(tmp_path), "--store-dir", STORE_DIR]

    code, summary = _run_cli(
        write_cli.main,
        ["set-metadata", _ORDER_SUMMARY, "warehouse=ENV_WAREHOUSE_NAME", *common],
    )
    assert code == 0
    assert summary["changed"] is True

    # Read it back through the READ CLI ``show`` verb (store API, not raw JSONL).
    code, result = _run_cli(query_cli.main, ["show", _ORDER_SUMMARY, *common])
    assert code == 0
    assert result["metadata"]["warehouse"] == "ENV_WAREHOUSE_NAME"

    # And confirm the write landed in the canonical store via the store API.
    store = InventoryStore(project_root=tmp_path, store_dir=STORE_DIR)
    record = {r.id: r for r in store.read()}[_ORDER_SUMMARY]
    assert record.metadata == {"warehouse": "ENV_WAREHOUSE_NAME"}


def test_write_cli_add_dep_then_reject_cycle(tmp_path):
    _bootstrap_into(tmp_path)
    common = ["--project-root", str(tmp_path), "--store-dir", STORE_DIR]

    # add-dep: a new, non-cyclic edge (products feeds order_summary). Lands in the store.
    code, summary = _run_cli(
        write_cli.main,
        [
            "add-dep",
            _ORDER_SUMMARY,
            "ingestion_pipeline:products",
            *common,
        ],
    )
    assert code == 0
    assert summary["changed"] is True

    store = InventoryStore(project_root=tmp_path, store_dir=STORE_DIR)
    record = {r.id: r for r in store.read()}[_ORDER_SUMMARY]
    assert "ingestion_pipeline:products" in record.upstreams

    # A cycle-creating add is rejected (DEPENDENCY_CYCLE, exit 2, nothing written):
    # stg_customers already (transitively) feeds order_summary, so making
    # stg_customers depend on order_summary closes a cycle.
    code, _ = _run_cli(
        write_cli.main,
        [
            "add-dep",
            "transformation_pipeline:stg_customers",
            _ORDER_SUMMARY,
            *common,
        ],
    )
    assert code == 2

    # The rejected edge changed nothing: stg_customers still has only its source.
    store = InventoryStore(project_root=tmp_path, store_dir=STORE_DIR)
    stg = {r.id: r for r in store.read()}["transformation_pipeline:stg_customers"]
    assert _ORDER_SUMMARY not in stg.upstreams
