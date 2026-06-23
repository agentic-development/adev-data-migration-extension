"""Cycle-guard tests for ``add-dep`` (Task 6).

``add-dep`` must reject any edge that would create a directed cycle in the
``(downstream, upstream)`` dependency graph with ``DEPENDENCY_CYCLE`` and write
nothing (Principle 6 — fail visibly, never a silent partial mutation). The check
runs **before** the store write, so a rejected edge leaves the prior JSONL unchanged.
A self-edge (``from == to``) is a one-node cycle and is rejected the same way.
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
            return {"id": rec.id, "upstreams": rec.upstreams}
    return None


def test_add_dep_rejects_self_cycle(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["add-dep", "table:a", "table:a", "--project-root", str(tmp_path)])
    assert rc == 2  # DEPENDENCY_CYCLE; nothing written
    assert _read_record(tmp_path, "table:a")["upstreams"] == []


def test_add_dep_rejects_two_node_cycle(tmp_path):
    # a depends on b already; adding b->a closes the cycle.
    _seed_store(tmp_path, [("table:a", "table", ["table:b"]), ("table:b", "table", [])])
    rc = main(["add-dep", "table:b", "table:a", "--project-root", str(tmp_path)])
    assert rc == 2  # DEPENDENCY_CYCLE; nothing written
    assert _read_record(tmp_path, "table:b")["upstreams"] == []


def test_add_dep_non_cycle_succeeds(tmp_path):
    _seed_store(
        tmp_path,
        [
            ("table:a", "table", []),
            ("table:b", "table", []),
            ("table:c", "table", []),
        ],
    )
    assert main(["add-dep", "table:a", "table:b", "--project-root", str(tmp_path)]) == 0
    assert main(["add-dep", "table:b", "table:c", "--project-root", str(tmp_path)]) == 0
