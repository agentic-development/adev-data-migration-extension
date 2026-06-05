"""Tests for backend error codes, data shapes, entity-id validation, and role protocols.

Task 1 contributes the error-code cases; Task 2 adds the data-shape/id-validation
cases; Task 3 adds the role-protocol shape assertions. All live in this module
because the plan routes the early type-surface tests here.
"""

import pytest

from backends import errors
from backends import roles
from backends import types


# ---------------------------------------------------------------------------
# Task 1: error codes + exit-code convention
# ---------------------------------------------------------------------------


def test_named_error_code_constants_exist():
    assert errors.UNKNOWN_BACKEND == "UNKNOWN_BACKEND"
    assert errors.INVALID_ENTITY_ID == "INVALID_ENTITY_ID"
    assert errors.INVALID_STATE == "INVALID_STATE"


def test_backend_error_carries_code_message_and_exit_code():
    err = errors.BackendError(errors.UNKNOWN_BACKEND, "duckdb")
    assert err.code == "UNKNOWN_BACKEND"
    assert err.message == "duckdb"
    # Validation failures default to exit code 2 per the engine-wide convention.
    assert err.exit_code == 2


def test_backend_error_str_renders_code_colon_message():
    err = errors.BackendError(errors.INVALID_ENTITY_ID, "bad id")
    assert str(err) == "INVALID_ENTITY_ID:bad id"


def test_backend_error_is_an_exception():
    with pytest.raises(errors.BackendError) as excinfo:
        raise errors.BackendError(errors.INVALID_STATE, "weird")
    assert excinfo.value.code == "INVALID_STATE"
    assert excinfo.value.exit_code == 2


def test_backend_error_accepts_explicit_exit_code():
    err = errors.BackendError("SOME_CODE", "detail", exit_code=3)
    assert err.exit_code == 3


# ---------------------------------------------------------------------------
# Task 2: data shapes + entity-id validation
# ---------------------------------------------------------------------------


def test_validate_entity_id_accepts_well_formed_id():
    # Returns the id unchanged on success so it can be used inline.
    assert types.validate_entity_id("stg:customers") == "stg:customers"
    assert types.validate_entity_id("model:order_summary") == "model:order_summary"
    # slug may contain digits, underscores, and dashes
    assert types.validate_entity_id("model:stg_orders_2024-q1") == "model:stg_orders_2024-q1"


@pytest.mark.parametrize(
    "bad_id",
    [
        "nocolon",            # missing colon separator
        "Model:customers",    # entity_type must be lowercase
        "1model:customers",   # entity_type may not lead with a digit
        "model:Bad Slug",     # slug charset violation (space, uppercase)
        "model:",             # empty slug
        ":customers",         # empty entity_type
        "model:cust:omers",   # too many colons
    ],
)
def test_validate_entity_id_rejects_malformed_ids(bad_id):
    with pytest.raises(errors.BackendError) as excinfo:
        types.validate_entity_id(bad_id)
    assert excinfo.value.code == errors.INVALID_ENTITY_ID
    assert excinfo.value.exit_code == 2


def test_validate_entity_id_allows_trailing_underscore_entity_type():
    # `model_` matches ^[a-z][a-z0-9_]*$ (underscore is a permitted body char).
    assert types.validate_entity_id("model_:customers") == "model_:customers"


def test_invalid_entity_id_echo_is_bounded_to_128_chars():
    long_id = "x" * 500  # no colon -> malformed, and very long
    with pytest.raises(errors.BackendError) as excinfo:
        types.validate_entity_id(long_id)
    assert excinfo.value.code == errors.INVALID_ENTITY_ID
    # The echoed id in the message must be bounded to 128 chars.
    assert len(excinfo.value.message) <= 128


def test_entity_record_constructs_and_exposes_fields():
    rec = types.EntityRecord(id="model:order_summary", entity_type="model", upstreams=["model:stg_orders"])
    assert rec.id == "model:order_summary"
    assert rec.entity_type == "model"
    assert rec.upstreams == ["model:stg_orders"]
    # optional projection fields default to None
    assert rec.phase_status is None
    assert rec.state is None
    assert rec.blocked_reason is None


def test_dependency_edge_constructs_exposes_fields_and_is_hashable():
    e1 = types.DependencyEdge(from_="model:order_summary", to="model:stg_orders")
    e2 = types.DependencyEdge(from_="model:order_summary", to="model:stg_orders")
    e3 = types.DependencyEdge(from_="model:order_summary", to="model:stg_customers")
    assert e1.from_ == "model:order_summary"
    assert e1.to == "model:stg_orders"
    # Equality + hashing by {from, to} for edge dedupe via a set.
    assert e1 == e2
    assert hash(e1) == hash(e2)
    assert len({e1, e2, e3}) == 2


def test_phase_state_and_blocked_reason_enums():
    assert {s.value for s in types.PhaseState} == {"done", "blocked", "in-progress"}
    assert {r.value for r in types.BlockedReason} == {
        "upstream-not-ready",
        "dangling-upstream",
        "no-driver",
    }


# ---------------------------------------------------------------------------
# Task 3: role Protocols + result shapes
# ---------------------------------------------------------------------------


def test_role_protocols_declare_spec_method_names():
    assert hasattr(roles.EntitySource, "list_entities")
    for name in ("upsert_status", "set_blocked_reason", "sync_edges"):
        assert hasattr(roles.StatusSink, name)
    for name in ("register_entities", "create_edges"):
        assert hasattr(roles.EntityRegistrar, name)


def test_backend_adapter_protocol_composes_all_three_roles():
    # The aggregate protocol declares every role method.
    for name in (
        "list_entities",
        "upsert_status",
        "set_blocked_reason",
        "sync_edges",
        "register_entities",
        "create_edges",
    ):
        assert hasattr(roles.BackendAdapter, name)


def test_role_protocols_are_runtime_checkable():
    # runtime_checkable Protocols expose the typing marker so isinstance works.
    assert getattr(roles.EntitySource, "_is_runtime_protocol", False)
    assert getattr(roles.StatusSink, "_is_runtime_protocol", False)
    assert getattr(roles.EntityRegistrar, "_is_runtime_protocol", False)
    assert getattr(roles.BackendAdapter, "_is_runtime_protocol", False)


def test_register_result_exposes_created_and_unchanged():
    res = roles.RegisterResult(created=["model:a"], unchanged=["model:b"])
    assert res.created == ["model:a"]
    assert res.unchanged == ["model:b"]


def test_edge_result_exposes_created_and_unchanged():
    e = types.DependencyEdge(from_="model:a", to="model:b")
    res = roles.EdgeResult(created=[e], unchanged=[])
    assert res.created == [e]
    assert res.unchanged == []


def test_result_shapes_default_to_empty_lists():
    rr = roles.RegisterResult()
    er = roles.EdgeResult()
    assert rr.created == [] and rr.unchanged == []
    assert er.created == [] and er.unchanged == []
