"""Fixture-target test (charter non-negotiable): frontier over the inventory STORE.

Mirrors ``test_frontier_fixture_target.py`` but sources topology from a **seeded
inventory store** (the system of record) instead of a registered ``FakeBackend``. It
exercises ``phase_ready`` / ``phase_blocked`` with NO injected source — the CLIs build
their default ``InventoryStoreSource`` over ``--store-dir`` — against the *real*
reference ``contracts/migration-phases.yaml`` (``default_required_upstream_phase:
VERIFY``) over the ``adev-migrations-eval`` entity set: three ``ingestion_pipeline``
staging entities (``stg_customers`` / ``stg_orders`` / ``stg_products``) as upstreams of
one ``transformation_pipeline:order_summary``.

The single variable under test is whether staging has reached ``VERIFY``:
  1. Gate held — staging at ``LOAD`` (< VERIFY): ``order_summary`` is excluded from the
     frontier and reported ``upstream-not-ready``.
  2. Gate released — staging stamped to ``VERIFY``: ``order_summary`` enters the frontier.

Charter quality attribute (non-negotiable): at least one acceptance check runs the
frontier against the fixture entity set read **from the store**. The store is seeded
only via the ``InventoryStore.write`` API (no direct ``inventory.db``/``inventory.jsonl``
access), so the access-surface guard stays green.
"""

import json
import shutil
from pathlib import Path

import phase_blocked
import phase_ready
from inventory.record import StoreRecord
from inventory.store import InventoryStore
from lifecycle_log import append_transition

REPO_ROOT = Path(__file__).resolve().parents[4]
EXT_ROOT = REPO_ROOT / "extensions/data-migration"
CONTRACT = EXT_ROOT / "contracts/migration-phases.yaml"

_STAGING = [
    "ingestion_pipeline:stg_customers",
    "ingestion_pipeline:stg_orders",
    "ingestion_pipeline:stg_products",
]
_SUMMARY = "transformation_pipeline:order_summary"


def _stage(tmp_path):
    """Copy the real reference contract under a project-root the path guard accepts."""
    dest = tmp_path / "contracts" / "migration-phases.yaml"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(CONTRACT, dest)
    log_dir = tmp_path / "lifecycle-state"
    log_dir.mkdir(parents=True, exist_ok=True)
    return dest, log_dir


def _seed_store(tmp_path):
    """Seed the inventory store with the adev-migrations-eval entity set (store API only)."""
    InventoryStore(tmp_path, "inventory").write(
        [StoreRecord(id=s, entity_type="ingestion_pipeline") for s in _STAGING]
        + [
            StoreRecord(
                id=_SUMMARY,
                entity_type="transformation_pipeline",
                upstreams=list(_STAGING),
            )
        ]
    )


def _stamp(tmp_path, log_dir, entity, to):
    slug = entity.split(":", 1)[1]
    append_transition(
        tmp_path, log_dir / f"{slug}.jsonl", entity=entity, from_="P_UNKNOWN", to=to
    )


def _ready_args(tmp_path, contract, log_dir):
    # No --backend / no injected source: default source = InventoryStoreSource(inventory).
    return phase_ready._build_parser().parse_args(
        [
            "--project-root",
            str(tmp_path),
            "--contract",
            str(contract),
            "--log-dir",
            str(log_dir),
            "--store-dir",
            "inventory",
        ]
    )


def _blocked_args(tmp_path, contract, log_dir):
    return phase_blocked._build_parser().parse_args(
        [
            "--project-root",
            str(tmp_path),
            "--contract",
            str(contract),
            "--log-dir",
            str(log_dir),
            "--store-dir",
            "inventory",
        ]
    )


def test_frontier_over_seeded_store_gate_held(tmp_path, capsys):
    contract, log_dir = _stage(tmp_path)
    _seed_store(tmp_path)
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")  # below the VERIFY gate

    # phase_ready reads topology from the store (no injected source).
    assert phase_ready.run(_ready_args(tmp_path, contract, log_dir)) == 0
    frontier = {r["entity"] for r in json.loads(capsys.readouterr().out)["frontier"]}
    assert _SUMMARY not in frontier  # gated out (upstream below VERIFY)

    assert phase_blocked.run(_blocked_args(tmp_path, contract, log_dir)) == 0
    blocked = json.loads(capsys.readouterr().out)
    unr = {r["entity"]: r for r in blocked["upstream_not_ready"]}
    assert _SUMMARY in unr
    assert set(unr[_SUMMARY]["blocking_upstreams"]) == set(_STAGING)


def test_frontier_over_seeded_store_gate_released(tmp_path, capsys):
    contract, log_dir = _stage(tmp_path)
    _seed_store(tmp_path)
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "VERIFY")  # gate released

    assert phase_ready.run(_ready_args(tmp_path, contract, log_dir)) == 0
    frontier = {
        r["entity"]: r["next_phase"]
        for r in json.loads(capsys.readouterr().out)["frontier"]
    }
    assert frontier[_SUMMARY] == "MODEL"  # now dispatchable

    assert phase_blocked.run(_blocked_args(tmp_path, contract, log_dir)) == 0
    blocked = json.loads(capsys.readouterr().out)
    everywhere = (
        {r["entity"] for r in blocked["dangling_upstreams"]}
        | {r["entity"] for r in blocked["no_driver"]}
        | {r["entity"] for r in blocked["upstream_not_ready"]}
    )
    assert _SUMMARY not in everywhere  # no longer blocked
