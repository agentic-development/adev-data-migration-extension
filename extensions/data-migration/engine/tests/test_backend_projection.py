"""Unit tests for the backend status projection library.

Exercises ``backend_projection`` against a ``FakeBackend`` test double, asserting on
its ``call_log``:

* status mapping (done / in-progress / blocked) for each entity (Task 1);
* every ``phase_blocked`` reason mapped to ``state="blocked"`` with the enumerated
  reason code passed verbatim to ``set_blocked_reason`` (Task 1);
* blocker clearing on the next projection (Task 1);
* topology-only edge convergence via ``sync_edges`` (Task 2);
* idempotent no-op on an unchanged second run (Task 3);
* the two-source split: the desired view derives from a store-backed source while the
  current view reads from the (separate) task backend, and the projection stays
  idempotent across the two distinct sources.

``project`` takes two distinct sources — ``project(contract, desired_source,
current_source, sink, ...)`` — so the desired set reads inventory-store truth while the
current view reads backend-present-state (the idempotency diff would collapse to zero if
both pointed at the same source). The phase-reached decision (done vs in-progress) is
supplied through an injected ``probe`` callable so tests stay subprocess-free.
"""

import shutil
from pathlib import Path

import backend_projection as bp
from backends.fake import FakeBackend
from backends.types import BlockedReason, DependencyEdge, EntityRecord, PhaseState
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


# ---------------------------------------------------------------------------
# Staging helpers (mirror the frontier fixture-target setup).
# ---------------------------------------------------------------------------


def _stage(tmp_path):
    """Copy the real reference contract under a project-root the path guard accepts."""
    dest = tmp_path / "contracts" / "migration-phases.yaml"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(CONTRACT, dest)
    log_dir = tmp_path / "lifecycle-state"
    log_dir.mkdir(parents=True, exist_ok=True)
    return dest, log_dir


def _stamp(tmp_path, log_dir, entity, to):
    slug = entity.split(":", 1)[1]
    append_transition(
        tmp_path, log_dir / f"{slug}.jsonl", entity=entity, from_="P_UNKNOWN", to=to
    )


def _backend(entities):
    be = FakeBackend()
    be.register_entities(entities)
    return be


def _summary_be():
    """A backend with three staging upstreams and one downstream summary."""
    return _backend(
        [EntityRecord(id=s, entity_type="ingestion_pipeline") for s in _STAGING]
        + [
            EntityRecord(
                id=_SUMMARY,
                entity_type="transformation_pipeline",
                upstreams=list(_STAGING),
            )
        ]
    )


def _calls(be, method):
    return [payload for (name, payload) in be.call_log if name == method]


# A probe that reports the entity's current phase as reached for the given phase
# iff the entity's stamped phase equals that phase. Subprocess-free.
def _make_probe(reached_phases):
    """Return a probe callable; ``reached_phases`` maps entity_id -> reached phase name."""

    def probe(project_root, log_dir, contract, entity_id, phase):
        return reached_phases.get(entity_id) == phase

    return probe


# Default probe: nothing reached (every current phase is in-progress unless told).
def _probe_none(project_root, log_dir, contract, entity_id, phase):
    return False


# ---------------------------------------------------------------------------
# Task 1: status + blocked-reason projection.
# ---------------------------------------------------------------------------


def test_status_done_when_phase_reached(tmp_path):
    contract, log_dir = _stage(tmp_path)
    be = _summary_be()
    # All staging verified; the probe reports VERIFY reached for each.
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "VERIFY")
    _stamp(tmp_path, log_dir, _SUMMARY, "VERIFY")  # downstream verified -> dispatchable later
    probe = _make_probe({s: "VERIFY" for s in _STAGING})

    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=probe)

    upserts = {p[0]: p for p in _calls(be, "upsert_status")}
    for s in _STAGING:
        assert upserts[s][2] == PhaseState.DONE.value
        assert upserts[s][1] == "VERIFY"


def test_status_in_progress_when_not_reached(tmp_path):
    contract, log_dir = _stage(tmp_path)
    be = _summary_be()
    # Staging verified so order_summary is NOT blocked; probe reports nothing reached
    # for order_summary, so its current phase is in-progress.
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "VERIFY")
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")
    probe = _make_probe({s: "VERIFY" for s in _STAGING})  # summary not reached

    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=probe)

    upserts = {p[0]: p for p in _calls(be, "upsert_status")}
    assert upserts[_SUMMARY][2] == PhaseState.IN_PROGRESS.value
    assert upserts[_SUMMARY][1] == "MODEL"


def test_blocked_maps_upstream_not_ready_verbatim(tmp_path):
    contract, log_dir = _stage(tmp_path)
    be = _summary_be()
    # Staging below VERIFY -> order_summary upstream-not-ready/blocked.
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")

    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=_probe_none)

    upserts = {p[0]: p for p in _calls(be, "upsert_status")}
    assert upserts[_SUMMARY][2] == PhaseState.BLOCKED.value
    reasons = {p[0]: p[1] for p in _calls(be, "set_blocked_reason")}
    assert reasons[_SUMMARY] == BlockedReason.UPSTREAM_NOT_READY.value


def test_blocked_maps_dangling_upstream_verbatim(tmp_path):
    contract, log_dir = _stage(tmp_path)
    # order_summary declares an upstream that is not registered -> dangling.
    be = _backend(
        [
            EntityRecord(
                id=_SUMMARY,
                entity_type="transformation_pipeline",
                upstreams=["ingestion_pipeline:ghost"],
            )
        ]
    )
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")

    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=_probe_none)

    upserts = {p[0]: p for p in _calls(be, "upsert_status")}
    assert upserts[_SUMMARY][2] == PhaseState.BLOCKED.value
    reasons = {p[0]: p[1] for p in _calls(be, "set_blocked_reason")}
    assert reasons[_SUMMARY] == BlockedReason.DANGLING_UPSTREAM.value


def test_blocked_maps_no_driver_verbatim(tmp_path, monkeypatch):
    contract, log_dir = _stage(tmp_path)
    # An upstream-less entity whose next-phase driver binding is absent -> no-driver.
    # Mirror test_phase_blocked: force the (entity_type, next_phase) binding to None so
    # next_action would exit 3; the classifier surfaces it as no-driver.
    eid = "ingestion_pipeline:lone"
    be = _backend([EntityRecord(id=eid, entity_type="ingestion_pipeline")])
    _stamp(tmp_path, log_dir, eid, "ENUMERATE")
    monkeypatch.setattr(bp.dg, "resolve_driver", lambda *a, **k: None)

    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=_probe_none)

    upserts = {p[0]: p for p in _calls(be, "upsert_status")}
    assert upserts[eid][2] == PhaseState.BLOCKED.value
    reasons = {p[0]: p[1] for p in _calls(be, "set_blocked_reason")}
    assert reasons[eid] == BlockedReason.NO_DRIVER.value


def test_clear_blocker_on_next_projection(tmp_path):
    contract, log_dir = _stage(tmp_path)
    be = _summary_be()
    # First: staging below VERIFY -> order_summary blocked.
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")
    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=_probe_none)
    assert {p[0]: p[1] for p in _calls(be, "set_blocked_reason")}.get(_SUMMARY)

    # Now staging reaches VERIFY -> order_summary no longer blocked.
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "VERIFY")
    probe = _make_probe({s: "VERIFY" for s in _STAGING})
    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=probe)

    # The summary's record no longer carries a blocked reason.
    rec = {e.id: e for e in be.list_entities()}[_SUMMARY]
    assert rec.state != PhaseState.BLOCKED.value
    assert rec.blocked_reason is None


def test_entity_ids_validated_and_bounded(tmp_path):
    contract, log_dir = _stage(tmp_path)
    be = _summary_be()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "VERIFY")
    probe = _make_probe({s: "VERIFY" for s in _STAGING})
    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=probe)
    # Every upsert id is a valid <=128-char entity id (FakeBackend validates on write).
    for payload in _calls(be, "upsert_status"):
        assert len(payload[0]) <= 128
        assert ":" in payload[0]


# ---------------------------------------------------------------------------
# Task 2: edge projection (sync_edges convergence).
# ---------------------------------------------------------------------------


def test_sync_edges_topology_only(tmp_path):
    contract, log_dir = _stage(tmp_path)
    be = _summary_be()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "VERIFY")
    probe = _make_probe({s: "VERIFY" for s in _STAGING})
    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=probe)

    syncs = _calls(be, "sync_edges")
    assert syncs, "expected a sync_edges call on first projection"
    edges = set(syncs[-1])
    # Topology only: {from, to} DependencyEdge instances, no phase field.
    for e in edges:
        assert isinstance(e, DependencyEdge)
        assert set(vars(e).keys()) == {"from_", "to"}
    assert edges == {DependencyEdge(from_=_SUMMARY, to=s) for s in _STAGING}


def test_edges_converge_add_and_remove(tmp_path):
    contract, log_dir = _stage(tmp_path)
    be = _summary_be()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "VERIFY")
    # Seed a stale edge that is NOT in the derived set; it must be removed on converge.
    stale = DependencyEdge(from_=_SUMMARY, to="ingestion_pipeline:stg_customers")
    bogus = DependencyEdge(from_="ingestion_pipeline:stg_orders", to="ingestion_pipeline:stg_products")
    be.sync_edges({stale, bogus})  # pre-existing backend edge state
    pre = len(be.call_log)
    probe = _make_probe({s: "VERIFY" for s in _STAGING})
    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=probe)

    # After projection the backend edge set equals the derived set (add + remove).
    assert be.edges() == {DependencyEdge(from_=_SUMMARY, to=s) for s in _STAGING}
    # The projection issued a sync_edges (the sets differed).
    assert any(name == "sync_edges" for name, _ in be.call_log[pre:])


# ---------------------------------------------------------------------------
# Task 3: idempotency (no-op on unchanged second run).
# ---------------------------------------------------------------------------


def test_second_run_is_noop(tmp_path):
    contract, log_dir = _stage(tmp_path)
    be = _summary_be()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")  # order_summary blocked
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")
    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=_probe_none)

    boundary = len(be.call_log)
    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=_probe_none)
    delta = be.call_log[boundary:]

    mutating = [name for name, _ in delta if name in {"upsert_status", "set_blocked_reason", "sync_edges"}]
    assert mutating == [], f"second run mutated: {mutating}"


def test_changed_entity_only_mutates_that_entity(tmp_path):
    contract, log_dir = _stage(tmp_path)
    be = _summary_be()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")
    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=_probe_none)

    # Advance exactly one staging entity; only it should be re-upserted on the next run.
    _stamp(tmp_path, log_dir, _STAGING[0], "VERIFY")
    boundary = len(be.call_log)
    probe = _make_probe({_STAGING[0]: "VERIFY"})
    bp.project(_load(contract), be, be, be, str(tmp_path), str(log_dir), probe=probe)
    delta = be.call_log[boundary:]

    upserted = {p[0] for name, p in delta if name == "upsert_status"}
    # stg_customers changed (LOAD->VERIFY); order_summary may change too as it can become
    # unblocked once its sole-changed upstream advances, but the other two staging entities
    # are unchanged and must NOT be re-upserted.
    assert _STAGING[1] not in upserted
    assert _STAGING[2] not in upserted
    assert _STAGING[0] in upserted


# ---------------------------------------------------------------------------
# Two-source split: desired from the inventory store, current from the backend.
# ---------------------------------------------------------------------------


def _seed_store(tmp_path):
    """Seed an inventory store with the staging + summary topology; return its source."""
    from inventory.record import StoreRecord
    from inventory.source import InventoryStoreSource
    from inventory.store import InventoryStore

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
    return InventoryStoreSource(tmp_path, "inventory")


def test_project_desired_from_store_current_from_backend(tmp_path):
    # Desired topology/status derives from the STORE; the current view + sink is a
    # SEPARATE backend (its present-state, no phase status yet). The projection writes
    # the store-derived truth into the backend. The two sources are distinct objects.
    contract, log_dir = _stage(tmp_path)
    store_source = _seed_store(tmp_path)
    backend = _summary_be()  # distinct from the desired source; entities registered
    assert backend is not store_source
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "VERIFY")
    probe = _make_probe({s: "VERIFY" for s in _STAGING})

    summary = bp.project(
        _load(contract), store_source, backend, backend, str(tmp_path), str(log_dir),
        probe=probe,
    )

    # The store-derived status was projected onto the backend (present-state had none).
    assert summary.status_upserts >= len(_STAGING)
    upserts = {p[0]: p for p in _calls(backend, "upsert_status")}
    for s in _STAGING:
        assert upserts[s][1] == "VERIFY"
    # Edges reflect the store topology.
    assert backend.edges() == {DependencyEdge(from_=_SUMMARY, to=s) for s in _STAGING}


def test_project_two_sources_idempotent_second_run(tmp_path):
    # With desired (store) and current (backend) distinct, the first run converges the
    # backend; the second run with no lifecycle change issues zero mutations.
    contract, log_dir = _stage(tmp_path)
    store_source = _seed_store(tmp_path)
    backend = _summary_be()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")  # order_summary blocked
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")
    bp.project(
        _load(contract), store_source, backend, backend, str(tmp_path), str(log_dir),
        probe=_probe_none,
    )

    boundary = len(backend.call_log)
    bp.project(
        _load(contract), store_source, backend, backend, str(tmp_path), str(log_dir),
        probe=_probe_none,
    )
    delta = backend.call_log[boundary:]
    mutating = [
        name
        for name, _ in delta
        if name in {"upsert_status", "set_blocked_reason", "sync_edges"}
    ]
    assert mutating == [], f"second run mutated: {mutating}"


# ---------------------------------------------------------------------------
# Shared contract loader (screens path; mirrors the engine CLIs).
# ---------------------------------------------------------------------------


def _load(contract_path):
    from phase_contract import load_contract

    root = contract_path.resolve().parents[1]
    return load_contract(str(root), str(contract_path))
