"""Security + behavior tests for the ``--attr key=value`` metadata filter.

The filter is generic over metadata (Principle 3 — no project-specific flags) and must
be **injection-proof** (Principle: path/input safety): the key is validated to
``[a-zA-Z0-9_-]+`` and both key and value are bound as SQLite parameters, never
string-concatenated into SQL or a JSON-path. A crafted key/value returns no rows (or a
usage error for a bad key) — it never alters the query.
"""

import contextlib
import io
import json

from inventory.record import StoreRecord, to_canonical_jsonl


def _seed(store_dir, records):
    store_dir.mkdir(parents=True, exist_ok=True)
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(records), encoding="utf-8"
    )


def _attr_store(tmp_path):
    """Three independent (no-edge) entities so all are topologically ``ready``."""
    records = [
        StoreRecord(id="table:a", entity_type="table", metadata={"country": "BR", "tier": "1"}),
        StoreRecord(id="table:b", entity_type="table", metadata={"country": "BR", "tier": "2"}),
        StoreRecord(id="table:c", entity_type="table", metadata={"country": "US", "tier": "1"}),
    ]
    _seed(tmp_path / "inventory", records)
    return tmp_path


def _run_json(tmp_path, *argv):
    from inventory.query_cli import _build_parser, run

    args = _build_parser().parse_args(
        [*argv, "--project-root", str(tmp_path), "--store-dir", "inventory"]
    )
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = run(args)
    assert code == 0
    return json.loads(buf.getvalue())


# --------------------------------------------------------------------------- #
# Behavior: equality filter, repeatable AND
# --------------------------------------------------------------------------- #
def test_attr_filters_by_metadata_equality(tmp_path):
    _attr_store(tmp_path)
    assert set(_run_json(tmp_path, "ready", "--attr", "country=BR")["ready"]) == {
        "table:a",
        "table:b",
    }


def test_attr_repeatable_is_AND(tmp_path):
    _attr_store(tmp_path)
    assert _run_json(tmp_path, "ready", "--attr", "country=BR", "--attr", "tier=1")[
        "ready"
    ] == ["table:a"]


def test_attr_no_match_is_empty_not_error(tmp_path):
    _attr_store(tmp_path)
    assert _run_json(tmp_path, "ready", "--attr", "country=ZZ")["ready"] == []


def test_attr_value_with_equals_splits_on_first(tmp_path):
    store_dir = tmp_path / "inventory"
    _seed(
        store_dir,
        [StoreRecord(id="table:a", entity_type="table", metadata={"expr": "a=b=c"})],
    )
    assert _run_json(tmp_path, "ready", "--attr", "expr=a=b=c")["ready"] == ["table:a"]


# --------------------------------------------------------------------------- #
# Security: charset validation + injection-proof binding
# --------------------------------------------------------------------------- #
def test_attr_key_charset_validated(tmp_path):
    from inventory.query_cli import main

    _attr_store(tmp_path)
    code = main(["ready", "--attr", "bad key=v", "--project-root", str(tmp_path), "--store-dir", "inventory"])
    assert code == 2  # space not in [a-zA-Z0-9_-]


def test_attr_missing_equals_is_usage_error(tmp_path):
    from inventory.query_cli import main

    _attr_store(tmp_path)
    code = main(["ready", "--attr", "noequals", "--project-root", str(tmp_path), "--store-dir", "inventory"])
    assert code == 2


def test_attr_key_with_sql_metachar_rejected(tmp_path):
    from inventory.query_cli import main

    _attr_store(tmp_path)
    # A key carrying a quote / JSON-path metachar is rejected by the charset gate.
    code = main(["ready", "--attr", "co'untry=BR", "--project-root", str(tmp_path), "--store-dir", "inventory"])
    assert code == 2


def test_attr_value_cannot_inject(tmp_path):
    # A crafted SQL-injection value is bound as a parameter -> matches no row, no error.
    _attr_store(tmp_path)
    assert _run_json(tmp_path, "ready", "--attr", "country=' OR 1=1 --")["ready"] == []


def test_attr_value_with_jsonpath_metachar_no_match(tmp_path):
    _attr_store(tmp_path)
    assert _run_json(tmp_path, "ready", "--attr", "country=$.country")["ready"] == []


# --------------------------------------------------------------------------- #
# Store-level filter method: parameter-bound, read-only
# --------------------------------------------------------------------------- #
def test_filter_ids_by_metadata_is_parameter_bound(tmp_path):
    from inventory.store import InventoryStore

    _attr_store(tmp_path)
    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    assert store.filter_ids_by_metadata([("country", "BR")]) == {"table:a", "table:b"}
    assert store.filter_ids_by_metadata([("country", "BR"), ("tier", "1")]) == {"table:a"}
    # Injection attempt bound as a value -> empty set, never raises.
    assert store.filter_ids_by_metadata([("country", "' OR 1=1 --")]) == set()


def test_attr_applies_to_id_taking_verbs(tmp_path):
    """The filter intersects with any verb's candidate id set (e.g. upstream)."""
    store_dir = tmp_path / "inventory"
    _seed(
        store_dir,
        [
            StoreRecord(id="table:a", entity_type="table", metadata={"country": "BR"}),
            StoreRecord(id="table:b", entity_type="table", metadata={"country": "US"}),
            StoreRecord(
                id="table:c",
                entity_type="table",
                upstreams=["table:a", "table:b"],
                metadata={"country": "BR"},
            ),
        ],
    )
    # upstream(c) = {a, b}; filtered to country=BR -> {a}
    assert _run_json(tmp_path, "upstream", "table:c", "--attr", "country=BR")[
        "upstream"
    ] == ["table:a"]
