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
