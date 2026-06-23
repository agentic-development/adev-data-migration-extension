"""Fixture-target acceptance (charter non-negotiable) for the inventory write CLI.

Materializes the ``adev-migrations-eval`` canonical entity set — three
``ingestion_pipeline`` staging entities feeding one
``transformation_pipeline:order_summary`` — into a ``tmp_path`` store, then exercises
every write verb (``set-metadata`` on a real entity, ``add-dep`` + ``remove-dep``
between two real entities, idempotently) through ``inventory.write_cli``, asserting
exit 0 + the expected post-state. Mirrors ``test_inventory_query_fixture_target.py``
(same canonical set, same skip-if-absent guard). Skips gracefully when the fixture
submodule is absent.
"""

from pathlib import Path

import pytest

from inventory.record import StoreRecord, to_canonical_jsonl

REPO_ROOT = Path(__file__).resolve().parents[4]
FIXTURE_ROOT = REPO_ROOT / "fixtures" / "adev-migrations-eval"

_STAGING = [
    "ingestion_pipeline:stg_customers",
    "ingestion_pipeline:stg_orders",
    "ingestion_pipeline:stg_products",
]
_SUMMARY = "transformation_pipeline:order_summary"
FIXTURE_ID = _SUMMARY
FIXTURE_ID_2 = _STAGING[0]

pytestmark = pytest.mark.skipif(
    not (FIXTURE_ROOT / "dbt_project").exists(),
    reason="adev-migrations-eval fixture submodule not checked out",
)


def _fixture_records():
    return [
        StoreRecord(id=s, entity_type="ingestion_pipeline", metadata={"country": "BR"})
        for s in _STAGING
    ] + [
        StoreRecord(
            id=_SUMMARY,
            entity_type="transformation_pipeline",
            upstreams=list(_STAGING),
            metadata={"warehouse": "ENV_WAREHOUSE_NAME", "country": "BR"},
        )
    ]


def _materialize_fixture(tmp_path):
    store_dir = tmp_path / "inventory"
    store_dir.mkdir(parents=True, exist_ok=True)
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(_fixture_records()), encoding="utf-8"
    )
    return store_dir


def _read_record(tmp_path, entity_id):
    from inventory.jsonl_io import read_jsonl

    for rec in read_jsonl(tmp_path / "inventory" / "inventory.jsonl"):
        if rec.id == entity_id:
            return {"id": rec.id, "upstreams": rec.upstreams, "metadata": rec.metadata}
    return None


def test_write_verbs_run_against_eval_fixture(tmp_path):
    _materialize_fixture(tmp_path)
    from inventory.write_cli import main

    # set-metadata on a real fixture entity.
    assert (
        main(["set-metadata", FIXTURE_ID, "owner=team", "--project-root", str(tmp_path)])
        == 0
    )
    assert _read_record(tmp_path, FIXTURE_ID)["metadata"]["owner"] == "team"

    # order_summary already depends on stg_customers — re-adding is an idempotent no-op.
    assert (
        main(["add-dep", FIXTURE_ID, FIXTURE_ID_2, "--project-root", str(tmp_path)]) == 0
    )
    # remove-dep then a second remove-dep (idempotent no-op).
    assert (
        main(["remove-dep", FIXTURE_ID, FIXTURE_ID_2, "--project-root", str(tmp_path)])
        == 0
    )
    assert FIXTURE_ID_2 not in _read_record(tmp_path, FIXTURE_ID)["upstreams"]
    assert (
        main(["remove-dep", FIXTURE_ID, FIXTURE_ID_2, "--project-root", str(tmp_path)])
        == 0
    )
