"""Fixture-target test (charter non-negotiable) for the cross-entity frontier.

Exercises ``phase_ready`` + ``phase_blocked`` against the *real* reference
``contracts/migration-phases.yaml`` (``default_required_upstream_phase: VERIFY``) over
the ``adev-migrations-eval`` entity set: three ``ingestion_pipeline`` staging entities
(``stg_customers``, ``stg_orders``, ``stg_products``) as upstreams of one
``transformation_pipeline:order_summary``.

The single variable under test is whether staging has reached ``VERIFY``:
  1. Gate held — staging at ``LOAD`` (< VERIFY): ``order_summary`` is excluded from the
     frontier and reported ``upstream-not-ready`` naming the un-verified staging entities.
  2. Gate released — staging stamped to ``VERIFY``: ``order_summary`` enters the frontier
     and is no longer blocked.
  3. Disjoint partition — frontier, blocked next-phase set, and terminal entities are
     pairwise disjoint over the entity set (spec Postcondition).
"""

import json
import shutil
from pathlib import Path

import phase_blocked
import phase_ready
from backends.fake import FakeBackend
from backends.types import EntityRecord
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


def _backend():
    be = FakeBackend()
    be.register_entities(
        [EntityRecord(id=s, entity_type="ingestion_pipeline") for s in _STAGING]
        + [
            EntityRecord(
                id=_SUMMARY,
                entity_type="transformation_pipeline",
                upstreams=list(_STAGING),
            )
        ]
    )
    return be


def _stamp(tmp_path, log_dir, entity, to):
    slug = entity.split(":", 1)[1]
    append_transition(tmp_path, log_dir / f"{slug}.jsonl", entity=entity, from_="P_UNKNOWN", to=to)


def _ready_args(tmp_path, contract, log_dir):
    return phase_ready._build_parser().parse_args(
        ["--project-root", str(tmp_path), "--contract", str(contract), "--log-dir", str(log_dir)]
    )


def _blocked_args(tmp_path, contract, log_dir):
    return phase_blocked._build_parser().parse_args(
        ["--project-root", str(tmp_path), "--contract", str(contract), "--log-dir", str(log_dir)]
    )


def test_gate_held_below_verify(tmp_path, capsys):
    contract, log_dir = _stage(tmp_path)
    be = _backend()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")  # below the VERIFY gate

    assert phase_ready.run(_ready_args(tmp_path, contract, log_dir), source=be) == 0
    frontier = {r["entity"] for r in json.loads(capsys.readouterr().out)["frontier"]}
    assert _SUMMARY not in frontier  # gated out

    assert phase_blocked.run(_blocked_args(tmp_path, contract, log_dir), source=be) == 0
    blocked = json.loads(capsys.readouterr().out)
    unr = {r["entity"]: r for r in blocked["upstream_not_ready"]}
    assert _SUMMARY in unr
    # All three un-verified staging entities are named as blockers.
    assert set(unr[_SUMMARY]["blocking_upstreams"]) == set(_STAGING)


def test_gate_released_at_verify(tmp_path, capsys):
    contract, log_dir = _stage(tmp_path)
    be = _backend()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "VERIFY")  # gate released

    assert phase_ready.run(_ready_args(tmp_path, contract, log_dir), source=be) == 0
    frontier = {r["entity"]: r["next_phase"] for r in json.loads(capsys.readouterr().out)["frontier"]}
    assert frontier[_SUMMARY] == "MODEL"  # now dispatchable

    assert phase_blocked.run(_blocked_args(tmp_path, contract, log_dir), source=be) == 0
    blocked = json.loads(capsys.readouterr().out)
    everywhere = (
        {r["entity"] for r in blocked["dangling_upstreams"]}
        | {r["entity"] for r in blocked["no_driver"]}
        | {r["entity"] for r in blocked["upstream_not_ready"]}
    )
    assert _SUMMARY not in everywhere  # no longer blocked


def test_disjoint_partition(tmp_path, capsys):
    contract, log_dir = _stage(tmp_path)
    be = _backend()
    # Mixed state: staging verified (terminal at VERIFY), order_summary dispatchable.
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "VERIFY")

    assert phase_ready.run(_ready_args(tmp_path, contract, log_dir), source=be) == 0
    frontier = {r["entity"] for r in json.loads(capsys.readouterr().out)["frontier"]}

    assert phase_blocked.run(_blocked_args(tmp_path, contract, log_dir), source=be) == 0
    blocked = json.loads(capsys.readouterr().out)
    blocked_ids = (
        {r["entity"] for r in blocked["dangling_upstreams"]}
        | {r["entity"] for r in blocked["no_driver"]}
        | {r["entity"] for r in blocked["upstream_not_ready"]}
    )
    # Terminal entities: the three staging entities (VERIFY is the terminal ingestion phase).
    terminal = set(_STAGING)

    # Pairwise disjoint over the entity set (spec Postcondition).
    assert frontier & blocked_ids == set()
    assert frontier & terminal == set()
    assert blocked_ids & terminal == set()
    # order_summary is in exactly the frontier here.
    assert _SUMMARY in frontier
