"""Tests for backend error codes, data shapes, entity-id validation, and role protocols.

Task 1 contributes the error-code cases; Task 2 adds the data-shape/id-validation
cases; Task 3 adds the role-protocol shape assertions. All live in this module
because the plan routes the early type-surface tests here.
"""

import pytest

from backends import errors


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
