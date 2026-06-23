"""Unit tests for the inventory write CLI (``set-metadata`` / ``add-dep`` / ``remove-dep``).

Covers the named-code surface (Task 1), the verb scaffold + JSON summary + exit map
(Task 2), idempotent edge mutation (Task 5), and the ``ENTITY_NOT_FOUND`` probe
(Task 7). Each test drives the importable ``inventory.write_cli.main`` in-process so
the CLI is testable without a subprocess.
"""

from inventory.record import StoreRecord, to_canonical_jsonl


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
