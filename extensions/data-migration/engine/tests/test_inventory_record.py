"""Unit tests for the inventory store error codes and record/serializer.

Task 1 contributes the error-construction assertions; Task 2 adds the
``StoreRecord`` / canonical-serializer / id-grammar / metadata-guard cases.
"""

import pytest


# ---------------------------------------------------------------------------
# Task 1: error codes module
# ---------------------------------------------------------------------------


def test_store_error_exit_code_and_render():
    from inventory.errors import StoreError, DUPLICATE_ENTITY_ID

    err = StoreError(DUPLICATE_ENTITY_ID, "table:x")
    assert err.exit_code == 2
    assert str(err) == "DUPLICATE_ENTITY_ID:table:x"


def test_store_error_codes_are_self_named_constants():
    from inventory import errors

    for name in (
        "DUPLICATE_ENTITY_ID",
        "INVALID_ENTITY_ID",
        "INVALID_METADATA",
        "MALFORMED_JSONL",
        "SCHEMA_MIGRATION_FAILED",
    ):
        value = getattr(errors, name)
        assert value == name, f"{name} constant value must equal its identifier"


def test_store_error_default_exit_code_is_two():
    from inventory.errors import StoreError, MALFORMED_JSONL

    assert StoreError(MALFORMED_JSONL, "line 4").exit_code == 2


def test_store_error_message_passes_bound_echo():
    # Non-printable / overlong messages are bounded + stripped (Principle 4 / 6).
    from inventory.errors import StoreError, INVALID_ENTITY_ID

    err = StoreError(INVALID_ENTITY_ID, "a" * 500 + "\x00b")
    rendered = str(err)
    # CODE: prefix + <=128 char bounded message, no control chars.
    assert rendered.startswith("INVALID_ENTITY_ID:")
    assert "\x00" not in rendered
    assert len(rendered.split(":", 1)[1]) <= 128
