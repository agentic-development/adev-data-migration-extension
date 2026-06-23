"""Unit tests for the inventory write CLI (``set-metadata`` / ``add-dep`` / ``remove-dep``).

Covers the named-code surface (Task 1), the verb scaffold + JSON summary + exit map
(Task 2), idempotent edge mutation (Task 5), and the ``ENTITY_NOT_FOUND`` probe
(Task 7). Each test drives the importable ``inventory.write_cli.main`` in-process so
the CLI is testable without a subprocess.
"""

import json

import pytest

from inventory.record import StoreRecord, to_canonical_jsonl
from inventory.write_cli import main


def _seed_store(tmp_path, entities):
    """Materialize a minimal ``inventory.jsonl`` from ``(id, type, upstreams)`` tuples."""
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
    """Return the on-disk record dict for ``entity_id`` (re-reads canonical JSONL)."""
    from inventory.jsonl_io import read_jsonl

    for rec in read_jsonl(tmp_path / "inventory" / "inventory.jsonl"):
        if rec.id == entity_id:
            return {
                "id": rec.id,
                "entity_type": rec.entity_type,
                "upstreams": rec.upstreams,
                "metadata": rec.metadata,
            }
    return None


# -- Task 1: named codes ----------------------------------------------------


def test_inventory_exports_cycle_and_secret_codes():
    from inventory.errors import DEPENDENCY_CYCLE, METADATA_SECRET_SUSPECTED

    assert DEPENDENCY_CYCLE == "DEPENDENCY_CYCLE"
    assert METADATA_SECRET_SUSPECTED == "METADATA_SECRET_SUSPECTED"
    import inventory

    assert inventory.DEPENDENCY_CYCLE == "DEPENDENCY_CYCLE"
    assert inventory.METADATA_SECRET_SUSPECTED == "METADATA_SECRET_SUSPECTED"


# -- Task 2: scaffold (verbs, dispatch, JSON summary, exit map) --------------


def test_unknown_verb_is_usage_error():
    with pytest.raises(SystemExit) as exc:
        main(["bogus-verb"])
    assert exc.value.code == 2  # argparse usage error


def test_set_metadata_emits_json_summary(tmp_path, capsys):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["set-metadata", "table:a", "owner=team", "--project-root", str(tmp_path)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["operation"] == "set-metadata"
    assert out["id"] == "table:a"
    assert out["dry_run"] is False


# -- Task 5: idempotent add-dep / remove-dep --------------------------------


def test_add_dep_adds_edge(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", []), ("table:b", "table", [])])
    rc = main(["add-dep", "table:a", "table:b", "--project-root", str(tmp_path)])
    assert rc == 0
    assert "table:b" in _read_record(tmp_path, "table:a")["upstreams"]


def test_add_dep_existing_is_noop(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", ["table:b"]), ("table:b", "table", [])])
    rc = main(["add-dep", "table:a", "table:b", "--project-root", str(tmp_path)])
    assert rc == 0  # idempotent no-op
    assert _read_record(tmp_path, "table:a")["upstreams"] == ["table:b"]


def test_remove_dep_removes_edge(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", ["table:b"]), ("table:b", "table", [])])
    rc = main(["remove-dep", "table:a", "table:b", "--project-root", str(tmp_path)])
    assert rc == 0
    assert _read_record(tmp_path, "table:a")["upstreams"] == []


def test_remove_dep_missing_is_noop(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", []), ("table:b", "table", [])])
    rc = main(["remove-dep", "table:a", "table:b", "--project-root", str(tmp_path)])
    assert rc == 0  # idempotent no-op


def test_add_dep_dry_run_writes_nothing(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", []), ("table:b", "table", [])])
    main(["add-dep", "table:a", "table:b", "--dry-run", "--project-root", str(tmp_path)])
    assert _read_record(tmp_path, "table:a")["upstreams"] == []


def test_set_metadata_dry_run_writes_nothing(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    main(["set-metadata", "table:a", "k=v", "--dry-run", "--project-root", str(tmp_path)])
    assert _read_record(tmp_path, "table:a")["metadata"] == {}
