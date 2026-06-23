"""Bounded-value + secret-heuristic tests for ``set-metadata`` (Tasks 3 + 4).

Task 3 — the value parse is a *bounded* JSON-literal-or-string: ``Infinity``/``NaN``/
``-Infinity`` are rejected, an over-byte-length value is rejected, and an over-nesting
value is rejected, all with ``INVALID_METADATA`` (no silent partial coercion).

Task 4 — credentials-by-name (Principle 4): a high-confidence secret pattern in a value
is rejected with ``METADATA_SECRET_SUSPECTED`` and nothing is written; an env-var
*name* is allowed.

NOTE: the secret literals below are synthetic, non-functional test fixtures — they
exist only to exercise the heuristic and are not real credentials.
"""

from inventory.record import StoreRecord, to_canonical_jsonl
from inventory.write_cli import main


def _seed_store(tmp_path, entities):
    store_dir = tmp_path / "inventory"
    store_dir.mkdir(parents=True, exist_ok=True)
    records = [
        StoreRecord(id=eid, entity_type=etype, upstreams=list(ups))
        for eid, etype, ups in entities
    ]
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(records), encoding="utf-8"
    )
    return store_dir


def _read_record(tmp_path, entity_id):
    from inventory.jsonl_io import read_jsonl

    for rec in read_jsonl(tmp_path / "inventory" / "inventory.jsonl"):
        if rec.id == entity_id:
            return {"id": rec.id, "upstreams": rec.upstreams, "metadata": rec.metadata}
    return None


# -- Task 3: bounded JSON-or-string parse -----------------------------------


def test_value_parsed_as_json_literal_when_valid(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    assert main(["set-metadata", "table:a", "rows=42", "--project-root", str(tmp_path)]) == 0
    assert _read_record(tmp_path, "table:a")["metadata"]["rows"] == 42  # int, not "42"


def test_value_stored_as_string_when_not_json(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    main(["set-metadata", "table:a", "owner=team-x", "--project-root", str(tmp_path)])
    assert _read_record(tmp_path, "table:a")["metadata"]["owner"] == "team-x"


def test_json_object_value_round_trips(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    main(["set-metadata", "table:a", '''cfg={"a": 1}''', "--project-root", str(tmp_path)])
    assert _read_record(tmp_path, "table:a")["metadata"]["cfg"] == {"a": 1}


def test_infinity_nan_rejected(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    for bad in ("Infinity", "NaN", "-Infinity"):
        rc = main(["set-metadata", "table:a", f"x={bad}", "--project-root", str(tmp_path)])
        assert rc == 2  # INVALID_METADATA — not stored as a float
    assert _read_record(tmp_path, "table:a")["metadata"] == {}


def test_oversize_value_rejected(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    huge = '"' + "x" * 100_000 + '"'
    rc = main(["set-metadata", "table:a", f"big={huge}", "--project-root", str(tmp_path)])
    assert rc == 2  # INVALID_METADATA (byte-length bound)
    assert _read_record(tmp_path, "table:a")["metadata"] == {}


def test_deep_nesting_rejected(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    deep = "[" * 200 + "]" * 200
    rc = main(["set-metadata", "table:a", f"d={deep}", "--project-root", str(tmp_path)])
    assert rc == 2  # INVALID_METADATA (nesting-depth bound)
    assert _read_record(tmp_path, "table:a")["metadata"] == {}


def test_malformed_key_value_is_usage_error(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["set-metadata", "table:a", "no-equals", "--project-root", str(tmp_path)])
    assert rc == 2


# -- Task 4: credentials-by-name secret heuristic ---------------------------


def test_high_confidence_secret_rejected(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    # Synthetic, non-functional patterns: AWS key id, GitHub token, PEM header.
    for secret in (
        "AKIAIOSFODNN7EXAMPLE",
        "ghp_0123456789abcdef0123456789abcdef0123",
        "-----BEGIN RSA PRIVATE KEY-----",
    ):
        rc = main(
            ["set-metadata", "table:a", f"cred={secret}", "--project-root", str(tmp_path)]
        )
        assert rc == 2  # METADATA_SECRET_SUSPECTED — nothing written
    assert _read_record(tmp_path, "table:a")["metadata"] == {}


def test_env_var_name_is_allowed(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(
        [
            "set-metadata",
            "table:a",
            "cred_env=AWS_SECRET_ACCESS_KEY",
            "--project-root",
            str(tmp_path),
        ]
    )
    assert rc == 0  # a NAME, not a literal — allowed
    assert _read_record(tmp_path, "table:a")["metadata"]["cred_env"] == "AWS_SECRET_ACCESS_KEY"
