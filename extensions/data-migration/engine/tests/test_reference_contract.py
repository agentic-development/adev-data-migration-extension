"""Fixture-target test (charter non-negotiable).

The reference ``contracts/migration-phases.yaml`` authored for the
``adev-migrations-eval`` fixture (legacy CSV pipeline -> dbt+DuckDB) MUST load and
validate clean through this loader/validator, and its ``SKILL_BY_PHASE`` projection
MUST contain the fixture's expected ``(entity_type, phase)`` driver bindings with
vendor-neutral driver kinds.
"""

from pathlib import Path

from phase_contract import load_contract, skill_by_phase, summary

REPO_ROOT = Path(__file__).resolve().parents[4]
CONTRACT = REPO_ROOT / "extensions/data-migration/contracts/migration-phases.yaml"
EXT_ROOT = REPO_ROOT / "extensions/data-migration"


def test_reference_contract_validates_clean():
    c = load_contract(EXT_ROOT, CONTRACT)  # no raise == clean
    assert summary(c)["ok"] is True


def test_reference_contract_expected_bindings():
    sbp = skill_by_phase(load_contract(EXT_ROOT, CONTRACT))
    keys = set(sbp.keys())
    # legacy -> dbt+DuckDB: an ingestion entity type and a transformation entity type
    assert any(et == "ingestion_pipeline" for et, _ in keys)
    assert any(et == "transformation_pipeline" for et, _ in keys)
    # every bound driver carries a vendor-neutral kind
    assert all(
        v["kind"] in {"cli", "specialist", "skill", "pipeline"} for v in sbp.values()
    )
    # every binding declares a command argv (non-empty list of strings)
    assert all(
        isinstance(v["command"], list) and v["command"] for v in sbp.values()
    )


def test_reference_contract_entity_type_names_are_vendor_neutral():
    c = load_contract(EXT_ROOT, CONTRACT)
    for et_name in c["entity_types"]:
        lowered = et_name.lower()
        # No source-system / cloud / target-framework concept in entity-type NAMES.
        for banned in ("dbt", "duckdb", "databricks", "adf", "csv", "snowflake"):
            assert banned not in lowered
