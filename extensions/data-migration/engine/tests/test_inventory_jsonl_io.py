"""Unit tests for the atomic JSONL reader/writer (Task 3).

Covers: well-formed parse into ``StoreRecord``s; ``MALFORMED_JSONL`` naming the
1-based line number for invalid-JSON / missing-key lines; canonical byte output;
temp-file + ``os.replace`` atomicity (no ``*.tmp`` residue; a simulated mid-write
crash leaves the prior committed file intact).
"""

import os
from unittest import mock

import pytest

from inventory.jsonl_io import read_jsonl, write_jsonl
from inventory.record import StoreRecord
from inventory.errors import StoreError


def _write_raw(path, text):
    path.write_text(text, encoding="utf-8")


def test_read_jsonl_parses_records(tmp_path):
    p = tmp_path / "inventory.jsonl"
    _write_raw(
        p,
        '{"id":"t:a","entity_type":"t","upstreams":[],"metadata":{}}\n'
        '{"id":"t:b","entity_type":"t","upstreams":["t:a"],"metadata":{"k":"v"}}\n',
    )
    recs = read_jsonl(p)
    assert [r.id for r in recs] == ["t:a", "t:b"]
    assert recs[1].upstreams == ["t:a"]
    assert recs[1].metadata == {"k": "v"}


def test_read_jsonl_missing_metadata_defaults_empty(tmp_path):
    p = tmp_path / "inventory.jsonl"
    _write_raw(p, '{"id":"t:a","entity_type":"t","upstreams":[]}\n')
    recs = read_jsonl(p)
    assert recs[0].metadata == {}


def test_read_jsonl_invalid_json_names_line(tmp_path):
    p = tmp_path / "inventory.jsonl"
    _write_raw(
        p,
        '{"id":"t:a","entity_type":"t","upstreams":[],"metadata":{}}\n'
        "not json at all\n",
    )
    with pytest.raises(StoreError) as e:
        read_jsonl(p)
    assert e.value.code == "MALFORMED_JSONL"
    assert "2" in str(e.value)  # 1-based line number


def test_read_jsonl_missing_required_key_names_line(tmp_path):
    p = tmp_path / "inventory.jsonl"
    _write_raw(p, '{"entity_type":"t","upstreams":[]}\n')  # no id
    with pytest.raises(StoreError) as e:
        read_jsonl(p)
    assert e.value.code == "MALFORMED_JSONL"
    assert "1" in str(e.value)


def test_write_jsonl_canonical_bytes(tmp_path):
    p = tmp_path / "inventory.jsonl"
    write_jsonl(p, [StoreRecord(id="t:b", entity_type="t"), StoreRecord(id="t:a", entity_type="t")])
    data = p.read_text(encoding="utf-8")
    lines = data.splitlines()
    assert '"id":"t:a"' in lines[0]
    assert '"id":"t:b"' in lines[1]
    assert data.endswith("\n")


def test_write_jsonl_leaves_no_tmp(tmp_path):
    p = tmp_path / "inventory.jsonl"
    write_jsonl(p, [StoreRecord(id="t:a", entity_type="t")])
    leftovers = [f for f in os.listdir(tmp_path) if f.endswith(".tmp")]
    assert leftovers == []


def test_write_jsonl_crash_preserves_prior_file(tmp_path):
    p = tmp_path / "inventory.jsonl"
    write_jsonl(p, [StoreRecord(id="t:a", entity_type="t")])
    original = p.read_text(encoding="utf-8")

    with mock.patch("inventory.jsonl_io.os.replace", side_effect=OSError("boom")):
        with pytest.raises(OSError):
            write_jsonl(p, [StoreRecord(id="t:zzz", entity_type="t")])

    # Prior committed file intact; no torn write; no tmp residue.
    assert p.read_text(encoding="utf-8") == original
    assert [f for f in os.listdir(tmp_path) if f.endswith(".tmp")] == []


def test_read_jsonl_empty_file_yields_no_records(tmp_path):
    p = tmp_path / "inventory.jsonl"
    _write_raw(p, "")
    assert read_jsonl(p) == []
