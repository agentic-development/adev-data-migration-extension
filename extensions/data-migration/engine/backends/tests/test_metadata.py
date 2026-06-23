"""Focused unit coverage for the opaque ``EntityRecord.metadata`` bag.

Exercises the canonical record default + populated construction, the
serialization guard naming the offending key, and lossless round-trip through the
in-memory fake adapter (the adev-native and beads round-trips live in their own
adapter suites). The eval-fixture metadata round-trip pins the charter
fixture-target: the eval entity set carries metadata through the fake losslessly.
"""

from __future__ import annotations

import pytest

from backends import errors, types
from backends.fake import FakeBackend


# -- Task 1: field default + populated construction + named code -------------

def test_entity_record_defaults_metadata_to_empty_dict():
    rec = types.EntityRecord(id="model:order_summary", entity_type="model")
    assert rec.metadata == {}


def test_entity_record_carries_populated_metadata():
    md = {"migration_class": "incremental", "source": {"sys": "legacy"}}
    rec = types.EntityRecord(id="model:o", entity_type="model", metadata=md)
    assert rec.metadata == md


def test_invalid_metadata_code_exists_and_is_exported():
    assert errors.INVALID_METADATA == "INVALID_METADATA"
    from backends import INVALID_METADATA  # re-exported at package surface

    assert INVALID_METADATA == "INVALID_METADATA"


# -- Task 2: serialization guard naming the offending key -------------------

def test_validate_metadata_rejects_non_serializable_naming_the_key():
    bad = {"safe": 1, "obj": object()}  # object() is not JSON-serializable
    with pytest.raises(errors.BackendError) as exc:
        types.validate_metadata(bad)
    assert exc.value.code == errors.INVALID_METADATA
    assert exc.value.exit_code == 2
    assert "obj" in exc.value.message  # the offending key is named


def test_validate_metadata_accepts_nested_json_serializable():
    types.validate_metadata({"a": {"b": [1, 2, {"c": None}]}})  # no raise


# -- Task 3: fake adapter round-trip + persist-time guard -------------------

def test_fake_round_trips_metadata_losslessly():
    a = FakeBackend()
    md = {"migration_class": "scd2", "tags": ["a", "b"], "n": {"deep": 1}}
    a.register_entities(
        [types.EntityRecord(id="model:o", entity_type="model", metadata=md)]
    )
    rec = {r.id: r for r in a.list_entities()}["model:o"]
    assert rec.metadata == md


def test_fake_rejects_non_serializable_metadata_on_register():
    a = FakeBackend()
    rec = types.EntityRecord(
        id="model:o", entity_type="model", metadata={"bad": object()}
    )
    with pytest.raises(errors.BackendError) as exc:
        a.register_entities([rec])
    assert exc.value.code == errors.INVALID_METADATA
    assert "bad" in exc.value.message


# -- Task 6: eval-fixture metadata round-trip (charter fixture-target) -------

_EVAL_METADATA = {
    "model:stg_customers": {"migration_class": "view", "src": {"sys": "legacy"}},
    "model:stg_orders": {"migration_class": "incremental"},
    "model:stg_products": {"tags": ["dim"]},
    "model:order_summary": {"migration_class": "scd2", "nested": {"k": [1, 2]}},
}


def test_eval_fixture_entities_round_trip_metadata_through_fake():
    a = FakeBackend()
    a.register_entities(
        [
            types.EntityRecord(id=eid, entity_type="model", metadata=md)
            for eid, md in _EVAL_METADATA.items()
        ]
    )
    listed = {r.id: r for r in a.list_entities()}
    for eid, md in _EVAL_METADATA.items():
        assert listed[eid].metadata == md
