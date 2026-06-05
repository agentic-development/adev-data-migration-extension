"""Direct unit tests for the in-memory FakeBackend.

Task 4 covers the basic role behaviors and the recorded call log; Task 5 adds the
idempotency + edge-convergence cases (appended below the Task 4 block).
"""

import pytest

from backends import errors, types
from backends.fake import FakeBackend


def _rec(id_, entity_type, upstreams=None):
    return types.EntityRecord(id=id_, entity_type=entity_type, upstreams=upstreams or [])


# ---------------------------------------------------------------------------
# Task 4: fake adapter + recorded call log
# ---------------------------------------------------------------------------


def test_fake_satisfies_backend_adapter_protocol():
    from backends.roles import BackendAdapter

    assert isinstance(FakeBackend(), BackendAdapter)


def test_register_then_list_round_trips_with_upstreams():
    fb = FakeBackend()
    fb.register_entities([
        _rec("model:stg_orders", "model"),
        _rec("model:order_summary", "model", ["model:stg_orders"]),
    ])
    listed = {e.id: e for e in fb.list_entities()}
    assert set(listed) == {"model:stg_orders", "model:order_summary"}
    assert listed["model:order_summary"].upstreams == ["model:stg_orders"]


def test_create_edges_then_listed_via_status_sink_roundtrip():
    fb = FakeBackend()
    edge = types.DependencyEdge(from_="model:order_summary", to="model:stg_orders")
    res = fb.create_edges([edge])
    assert edge in res.created


def test_upsert_status_sets_phase_and_state():
    fb = FakeBackend()
    fb.register_entities([_rec("model:stg_orders", "model")])
    fb.upsert_status("model:stg_orders", "translate", "done")
    rec = {e.id: e for e in fb.list_entities()}["model:stg_orders"]
    assert rec.phase_status == "translate"
    assert rec.state == "done"


def test_upsert_status_rejects_state_outside_enum():
    fb = FakeBackend()
    fb.register_entities([_rec("model:stg_orders", "model")])
    with pytest.raises(errors.BackendError) as excinfo:
        fb.upsert_status("model:stg_orders", "translate", "weird")
    assert excinfo.value.code == errors.INVALID_STATE
    assert excinfo.value.exit_code == 2


def test_upsert_status_accepts_all_enumerated_states():
    fb = FakeBackend()
    fb.register_entities([_rec("model:stg_orders", "model")])
    for state in ("done", "blocked", "in-progress"):
        fb.upsert_status("model:stg_orders", "translate", state)


def test_set_blocked_reason_accepts_enumerated_code():
    fb = FakeBackend()
    fb.register_entities([_rec("model:stg_orders", "model")])
    fb.upsert_status("model:stg_orders", "translate", "blocked")
    fb.set_blocked_reason("model:stg_orders", "upstream-not-ready")
    rec = {e.id: e for e in fb.list_entities()}["model:stg_orders"]
    assert rec.blocked_reason == "upstream-not-ready"


def test_set_blocked_reason_rejects_non_enumerated_with_invalid_state():
    fb = FakeBackend()
    fb.register_entities([_rec("model:stg_orders", "model")])
    with pytest.raises(errors.BackendError) as excinfo:
        fb.set_blocked_reason("model:stg_orders", "not-a-real-reason")
    # No separate INVALID_REASON code — a bad reason is INVALID_STATE.
    assert excinfo.value.code == errors.INVALID_STATE
    assert excinfo.value.exit_code == 2


def test_call_log_records_every_mutating_call():
    fb = FakeBackend()
    fb.register_entities([_rec("model:stg_orders", "model")])
    fb.create_edges([types.DependencyEdge(from_="model:a_b", to="model:stg_orders")])
    fb.upsert_status("model:stg_orders", "translate", "done")
    fb.set_blocked_reason("model:stg_orders", "no-driver")
    fb.sync_edges([])
    methods = [c[0] for c in fb.call_log]
    assert methods == [
        "register_entities",
        "create_edges",
        "upsert_status",
        "set_blocked_reason",
        "sync_edges",
    ]


def test_list_entities_is_not_recorded_as_a_mutating_call():
    fb = FakeBackend()
    fb.register_entities([_rec("model:stg_orders", "model")])
    fb.list_entities()
    methods = [c[0] for c in fb.call_log]
    assert "list_entities" not in methods


def test_malformed_entity_id_raises_invalid_entity_id_on_role_methods():
    fb = FakeBackend()
    with pytest.raises(errors.BackendError) as e1:
        fb.register_entities([_rec("BadId", "model")])
    assert e1.value.code == errors.INVALID_ENTITY_ID

    with pytest.raises(errors.BackendError) as e2:
        fb.upsert_status("BadId", "translate", "done")
    assert e2.value.code == errors.INVALID_ENTITY_ID

    with pytest.raises(errors.BackendError) as e3:
        fb.create_edges([types.DependencyEdge(from_="BadId", to="model:ok")])
    assert e3.value.code == errors.INVALID_ENTITY_ID


# ---------------------------------------------------------------------------
# Task 5: idempotency + edge convergence
# ---------------------------------------------------------------------------


def test_reregistering_existing_id_is_no_duplicate_and_reports_unchanged():
    fb = FakeBackend()
    rec = _rec("model:stg_orders", "model")
    first = fb.register_entities([rec])
    assert first.created == ["model:stg_orders"]
    second = fb.register_entities([rec])
    assert second.created == []
    assert second.unchanged == ["model:stg_orders"]
    # No duplicate entity in the store.
    assert len(fb.list_entities()) == 1


def test_reregistering_with_changed_fields_updates_in_place_no_duplicate():
    fb = FakeBackend()
    fb.register_entities([_rec("model:order_summary", "model", [])])
    res = fb.register_entities([_rec("model:order_summary", "model", ["model:stg_orders"])])
    # Updated in place, reported as unchanged (existing id), no duplicate.
    assert res.unchanged == ["model:order_summary"]
    assert res.created == []
    listed = fb.list_entities()
    assert len(listed) == 1
    assert listed[0].upstreams == ["model:stg_orders"]


def test_duplicate_create_edges_is_noop_reported_unchanged():
    fb = FakeBackend()
    edge = types.DependencyEdge(from_="model:order_summary", to="model:stg_orders")
    first = fb.create_edges([edge])
    assert first.created == [edge]
    second = fb.create_edges([edge])
    assert second.created == []
    assert second.unchanged == [edge]
    assert fb.edges() == {edge}


def test_upsert_status_with_identical_values_is_idempotent():
    fb = FakeBackend()
    fb.register_entities([_rec("model:stg_orders", "model")])
    fb.upsert_status("model:stg_orders", "translate", "done")
    fb.upsert_status("model:stg_orders", "translate", "done")
    rec = {e.id: e for e in fb.list_entities()}["model:stg_orders"]
    assert rec.phase_status == "translate"
    assert rec.state == "done"
    # Idempotent calls are flagged unchanged in the call log.
    last = fb.call_log[-1]
    assert last[0] == "upsert_status"
    assert last[1][-1] is True  # unchanged flag


def test_sync_edges_converges_add_missing_and_remove_stale():
    fb = FakeBackend()
    e1 = types.DependencyEdge(from_="model:order_summary", to="model:stg_orders")
    e2 = types.DependencyEdge(from_="model:order_summary", to="model:stg_customers")
    e3 = types.DependencyEdge(from_="model:order_summary", to="model:stg_products")
    fb.create_edges([e1, e2])
    # Sync to a different set: e1 stays, e2 removed (stale), e3 added (missing).
    fb.sync_edges([e1, e3])
    assert fb.edges() == {e1, e3}


def test_sync_edges_is_not_additive_only():
    fb = FakeBackend()
    e1 = types.DependencyEdge(from_="model:a_x", to="model:b_y")
    fb.create_edges([e1])
    fb.sync_edges([])  # empty target -> all stale removed
    assert fb.edges() == set()


def test_clearing_blocked_state_removes_blocked_reason():
    fb = FakeBackend()
    fb.register_entities([_rec("model:stg_orders", "model")])
    fb.upsert_status("model:stg_orders", "translate", "blocked")
    fb.set_blocked_reason("model:stg_orders", "upstream-not-ready")
    rec = {e.id: e for e in fb.list_entities()}["model:stg_orders"]
    assert rec.blocked_reason == "upstream-not-ready"
    # Moving to a non-blocked state clears the stored blocked_reason.
    fb.upsert_status("model:stg_orders", "translate", "done")
    rec = {e.id: e for e in fb.list_entities()}["model:stg_orders"]
    assert rec.blocked_reason is None
