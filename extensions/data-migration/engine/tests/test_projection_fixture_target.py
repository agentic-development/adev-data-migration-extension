"""Fixture-target test (charter non-negotiable) for backend status projection.

Projects the ``adev-migrations-eval`` entity set onto a ``FakeBackend`` ``StatusSink``
through the real reference contract (``contracts/migration-phases.yaml``,
``default_required_upstream_phase: VERIFY``): three ``ingestion_pipeline`` staging
entities (``stg_customers``, ``stg_orders``, ``stg_products``) upstream of one
``transformation_pipeline:order_summary``.

Mirrors ``test_frontier_fixture_target.py``. With staging held below ``VERIFY``,
``order_summary`` is ``upstream-not-ready``/blocked. This test pins (spec Acceptance
Criterion 8):

1. the concrete ``upsert_status`` / ``set_blocked_reason`` / ``sync_edges`` calls the
   projection issues over the eval entity set with ``order_summary`` blocked; and
2. that a re-run with no lifecycle change is a no-op (zero new mutations in the
   ``call_log``).
"""

import shutil
from pathlib import Path

import project_status
from backends.fake import FakeBackend
from backends.types import (
    BlockedReason,
    DependencyEdge,
    EntityRecord,
    PhaseState,
)
from lifecycle_log import append_transition
from phase_contract import load_contract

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
    append_transition(
        tmp_path, log_dir / f"{slug}.jsonl", entity=entity, from_="P_UNKNOWN", to=to
    )


def _args(tmp_path, contract, log_dir, *extra):
    return project_status._build_parser().parse_args(
        [
            "--project-root",
            str(tmp_path),
            "--contract",
            str(contract),
            "--log-dir",
            str(log_dir),
            *extra,
        ]
    )


def _calls(be, method):
    return [payload for (name, payload) in be.call_log if name == method]


def test_fixture_projection_calls(tmp_path):
    contract, log_dir = _stage(tmp_path)
    be = _backend()
    # Staging at LOAD (< VERIFY): order_summary blocked upstream-not-ready.
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")

    code = project_status.run(_args(tmp_path, contract, log_dir), source=be, sink=be)
    assert code == 0

    # --- upsert_status: every entity projected, with the eval-set states. ---
    upserts = {p[0]: p for p in _calls(be, "upsert_status")}
    assert set(upserts) == set(_STAGING) | {_SUMMARY}
    for s in _STAGING:
        # Staging at LOAD: not blocked (terminal phase is VERIFY, LOAD has a driver and
        # no upstreams) and LOAD not probed reached -> in-progress.
        assert upserts[s][1] == "LOAD"
        assert upserts[s][2] == PhaseState.IN_PROGRESS.value
    # order_summary blocked at its current phase (MODEL).
    assert upserts[_SUMMARY][1] == "MODEL"
    assert upserts[_SUMMARY][2] == PhaseState.BLOCKED.value

    # --- set_blocked_reason: order_summary, upstream-not-ready, verbatim. ---
    reasons = {p[0]: p[1] for p in _calls(be, "set_blocked_reason")}
    assert reasons == {_SUMMARY: BlockedReason.UPSTREAM_NOT_READY.value}

    # --- sync_edges: the three depends_on edges, topology only. ---
    syncs = _calls(be, "sync_edges")
    assert len(syncs) == 1
    assert set(syncs[0]) == {DependencyEdge(from_=_SUMMARY, to=s) for s in _STAGING}

    # The backend now mirrors the lifecycle-derived truth.
    rec = {e.id: e for e in be.list_entities()}[_SUMMARY]
    assert rec.state == PhaseState.BLOCKED.value
    assert rec.blocked_reason == BlockedReason.UPSTREAM_NOT_READY.value
    assert be.edges() == {DependencyEdge(from_=_SUMMARY, to=s) for s in _STAGING}


def test_fixture_projection_rerun_noop(tmp_path):
    contract, log_dir = _stage(tmp_path)
    be = _backend()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")

    assert project_status.run(_args(tmp_path, contract, log_dir), source=be, sink=be) == 0
    boundary = len(be.call_log)

    # Re-run with no lifecycle change -> zero new status/reason/edge mutations.
    assert project_status.run(_args(tmp_path, contract, log_dir), source=be, sink=be) == 0
    delta = be.call_log[boundary:]
    mutating = [
        name
        for name, _ in delta
        if name in {"upsert_status", "set_blocked_reason", "sync_edges"}
    ]
    assert mutating == [], f"re-run mutated: {mutating}"


def test_fixture_dry_run_writes_nothing(tmp_path, capsys):
    import json

    contract, log_dir = _stage(tmp_path)
    be = _backend()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")

    code = project_status.run(
        _args(tmp_path, contract, log_dir, "--dry-run"), source=be, sink=be
    )
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["dry_run"] is True
    # Would-be mutations reported; no StatusSink write issued against the eval set.
    assert summary["status_upserts"] == 4  # three staging + order_summary
    assert summary["blocked_reasons"] == 1
    assert summary["edge_syncs"] == 1
    assert [n for n, _ in be.call_log if n in {"upsert_status", "set_blocked_reason", "sync_edges"}] == []


# Reference: the contract loads cleanly under the staged project-root (guards the path).
def test_reference_contract_loads(tmp_path):
    contract, _log_dir = _stage(tmp_path)
    loaded = load_contract(str(tmp_path), str(contract))
    assert (loaded.get("dependencies") or {}).get("default_required_upstream_phase") == "VERIFY"
