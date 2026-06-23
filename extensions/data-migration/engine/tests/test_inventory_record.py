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


# ---------------------------------------------------------------------------
# Task 2: StoreRecord + canonical serializer + id grammar + metadata guard
# ---------------------------------------------------------------------------


def test_to_canonical_json_sorts_keys():
    from inventory.record import StoreRecord, to_canonical_json

    rec = StoreRecord(
        id="ingestion_pipeline:stg_orders",
        entity_type="ingestion_pipeline",
        upstreams=["ingestion_pipeline:stg_customers"],
        metadata={"zeta": 1, "alpha": 2},
    )
    line = to_canonical_json(rec)
    # Keys appear in sorted order; compact separators; no trailing newline at the
    # single-object level.
    assert line.index('"alpha"') < line.index('"zeta"')
    assert line.index('"entity_type"') < line.index('"id"') < line.index('"metadata"')
    assert ", " not in line and ": " not in line  # compact separators


def test_to_canonical_jsonl_is_id_sorted_and_byte_stable():
    from inventory.record import StoreRecord, to_canonical_jsonl

    recs = [
        StoreRecord(id="t:b", entity_type="t"),
        StoreRecord(id="t:a", entity_type="t"),
    ]
    out1 = to_canonical_jsonl(recs)
    out2 = to_canonical_jsonl(list(reversed(recs)))
    # id-sorted, byte-identical regardless of input order.
    assert out1 == out2
    # one object per line + trailing newline.
    assert out1.endswith("\n")
    lines = out1.splitlines()
    assert len(lines) == 2
    assert '"id":"t:a"' in lines[0]
    assert '"id":"t:b"' in lines[1]


def test_invalid_entity_id_grammar_rejected():
    from inventory.record import StoreRecord, validate_id
    from inventory.errors import StoreError

    for bad in ("NoColon", "Upper:slug", "t:", ":slug", "t:bad slug"):
        with pytest.raises(StoreError) as e:
            validate_id(bad)
        assert e.value.code == "INVALID_ENTITY_ID"
    # also enforced at canonical serialization time
    with pytest.raises(StoreError) as e2:
        to_canonical_json_bad = __import__(
            "inventory.record", fromlist=["to_canonical_json"]
        ).to_canonical_json
        to_canonical_json_bad(StoreRecord(id="BAD", entity_type="t"))
    assert e2.value.code == "INVALID_ENTITY_ID"


def test_invalid_entity_id_control_char_rejected():
    from inventory.record import validate_id
    from inventory.errors import StoreError

    with pytest.raises(StoreError) as e:
        validate_id("t:slug\nx")
    assert e.value.code == "INVALID_ENTITY_ID"


def test_invalid_entity_id_over_length_rejected():
    from inventory.record import validate_id
    from inventory.errors import StoreError

    with pytest.raises(StoreError) as e:
        validate_id("t:" + "a" * 600)
    assert e.value.code == "INVALID_ENTITY_ID"


def test_metadata_non_serializable_rejected_naming_key():
    from inventory.record import StoreRecord, to_canonical_json
    from inventory.errors import StoreError

    rec = StoreRecord(id="t:x", entity_type="t", metadata={"k": object()})
    with pytest.raises(StoreError) as e:
        to_canonical_json(rec)
    assert e.value.code == "INVALID_METADATA"
    assert "k" in str(e.value)


def test_metadata_defaults_to_empty_dict():
    from inventory.record import StoreRecord

    rec = StoreRecord(id="t:x", entity_type="t")
    assert rec.metadata == {}
    assert rec.upstreams == []
