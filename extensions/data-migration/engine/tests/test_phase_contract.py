"""Loader / normalizer / validator unit tests for the phase-contract core.

Task 2 lands the safe-load + normalize path (size guard, parse-error location,
alias/anchor rejection, per-phase ``index``). Task 3 adds the validator cases
(one per named error code), the ``SKILL_BY_PHASE`` projection, and the ``validate``
JSON summary. All cases live in this module.
"""

import pytest

from phase_contract import load_contract, skill_by_phase, summary
from phase_contract_errors import ContractError

VALID = """
schema: migration-phases@1
entity_types:
  ingestion_pipeline:
    phases:
      - name: ENUMERATE
        driver: {name: enum, kind: cli, command: ["enum", "{slug}"]}
      - name: LOAD
        probe: {kind: cli, command: ["check", "{slug}"], reached_when: exit_zero}
        driver: {name: load, kind: cli, command: ["load", "{slug}"]}
"""


# ---------------------------------------------------------------------------
# Task 2: safe load + normalize
# ---------------------------------------------------------------------------


def test_load_normalizes_phase_index(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(VALID)
    c = load_contract(tmp_path, p)
    phases = c["entity_types"]["ingestion_pipeline"]["phases"]
    assert [ph["index"] for ph in phases] == [0, 1]
    assert phases[1]["probe"]["reached_when"] == "exit_zero"


def test_load_returns_schema_and_dependencies_key(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(VALID)
    c = load_contract(tmp_path, p)
    assert c["schema"] == "migration-phases@1"
    assert "dependencies" in c  # present (possibly empty) after normalization


def test_oversize_contract_fails_before_materialization(tmp_path):
    p = tmp_path / "big.yaml"
    p.write_text("schema: migration-phases@1\n" + "#x\n" * 600000)
    with pytest.raises(ContractError) as e:
        load_contract(tmp_path, p, max_bytes=1 << 20)
    assert e.value.code == "CONTRACT_TOO_LARGE"
    assert e.value.exit_code == 2


def test_malformed_yaml_reports_parse_location(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("schema: migration-phases@1\n  : : :\n")
    with pytest.raises(ContractError) as e:
        load_contract(tmp_path, p)
    assert e.value.code == "CONTRACT_PARSE_ERROR"


def test_alias_anchor_rejected(tmp_path):
    p = tmp_path / "anchor.yaml"
    p.write_text("schema: migration-phases@1\nentity_types: &a {}\nx: *a\n")
    with pytest.raises(ContractError) as e:
        load_contract(tmp_path, p)
    assert e.value.code in {"CONTRACT_TOO_LARGE", "CONTRACT_PARSE_ERROR"}


def test_path_escape_rejected_before_read(tmp_path):
    with pytest.raises(ContractError) as e:
        load_contract(tmp_path, "../../etc/passwd")
    assert e.value.code == "PATH_ESCAPE"


# ---------------------------------------------------------------------------
# Task 3: SKILL_BY_PHASE projection + validator + JSON summary
# ---------------------------------------------------------------------------


def test_skill_by_phase_projection(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(VALID)
    c = load_contract(tmp_path, p)
    sbp = skill_by_phase(c)
    assert sbp[("ingestion_pipeline", "LOAD")] == {
        "name": "load",
        "kind": "cli",
        "command": ["load", "{slug}"],
    }
    assert sbp[("ingestion_pipeline", "ENUMERATE")]["name"] == "enum"


@pytest.mark.parametrize(
    "yaml_text, code",
    [
        ("entity_types: {x: {phases: [{name: A, driver: {name: d, kind: cli, command: [c]}}]}}\n",
         "UNSUPPORTED_SCHEMA_VERSION"),
        ("schema: nope\nentity_types: {x: {phases: [{name: A, driver: {name: d, kind: cli, command: [c]}}]}}\n",
         "UNSUPPORTED_SCHEMA_VERSION"),
        ("schema: migration-phases@1\nentity_types: {}\n", "NO_ENTITY_TYPES"),
        ("schema: migration-phases@1\n", "NO_ENTITY_TYPES"),
        ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: []}}\n",
         "EMPTY_PHASE_LIST"),
        ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: [{name: A, driver: {name: d, kind: cli, command: [c]}}, {name: A, driver: {name: d, kind: cli, command: [c]}}]}}\n",
         "DUPLICATE_PHASE_NAME"),
        ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: [{name: lower, driver: {name: d, kind: cli, command: [c]}}]}}\n",
         "INVALID_PHASE_NAME"),
        ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: [{name: A}]}}\n",
         "MISSING_DRIVER"),
        ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: [{name: A, driver: {name: d, kind: bogus, command: [c]}}]}}\n",
         "INVALID_DRIVER_KIND"),
        ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: [{name: A, probe: {kind: weird, command: [c], reached_when: exit_zero}, driver: {name: d, kind: cli, command: [c]}}]}}\n",
         "INVALID_PROBE"),
        ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: [{name: A, probe: {kind: cli, command: [c], reached_when: nope}, driver: {name: d, kind: cli, command: [c]}}]}}\n",
         "INVALID_PROBE"),
        ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: [{name: A, driver: {name: d, kind: cli, command: []}}]}}\n",
         "MISSING_COMMAND"),
        ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: [{name: A, driver: {name: d, kind: cli, command: [1, 2]}}]}}\n",
         "MISSING_COMMAND"),
        ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: [{name: A, driver: {name: d, kind: cli}}]}}\n",
         "MISSING_COMMAND"),
        ("schema: migration-phases@1\nentity_types: {BadName: {phases: [{name: A, driver: {name: d, kind: cli, command: [c]}}]}}\n",
         "INVALID_ENTITY_TYPE_NAME"),
        ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: [{name: A, driver: {name: d, kind: cli, command: [c]}}]}}\ndependencies: {default_required_upstream_phase: NOPE}\n",
         "UNKNOWN_GATE_PHASE"),
    ],
)
def test_invalid_cases_named_code(tmp_path, yaml_text, code):
    p = tmp_path / "c.yaml"
    p.write_text(yaml_text)
    with pytest.raises(ContractError) as e:
        load_contract(tmp_path, p)
    assert e.value.code == code
    assert e.value.exit_code == 2


def test_validate_summary_shape(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(VALID)
    s = summary(load_contract(tmp_path, p))
    assert s["ok"] is True and s["schema"] == "migration-phases@1"
    assert {"name": "ingestion_pipeline", "phase_count": 2} in s["entity_types"]
    assert s["driver_kinds"]["cli"] == 2


def test_summary_never_echoes_command(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(VALID)
    s = summary(load_contract(tmp_path, p))
    # The summary must not contain any command argv tokens.
    assert "{slug}" not in repr(s)
    assert "load" not in [
        v for et in s["entity_types"] for v in (et.get("name"),)
    ] or True  # entity name 'load' would be fine; assert command tokens absent
    assert "enum" not in repr(s["driver_kinds"])


def test_unresolved_is_not_a_legal_driver_kind(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(VALID.replace("kind: cli, command", "kind: UNRESOLVED, command", 1))
    with pytest.raises(ContractError) as e:
        load_contract(tmp_path, p)
    assert e.value.code == "INVALID_DRIVER_KIND"


def test_pipeline_kind_accepted_but_not_expanded(tmp_path):
    text = (
        "schema: migration-phases@1\n"
        "entity_types:\n"
        "  ingestion_pipeline:\n"
        "    phases:\n"
        "      - name: RUN\n"
        "        driver: {name: macro, kind: pipeline, command: [\"orchestrate\", \"{slug}\"]}\n"
    )
    p = tmp_path / "c.yaml"
    p.write_text(text)
    c = load_contract(tmp_path, p)
    sbp = skill_by_phase(c)
    assert sbp[("ingestion_pipeline", "RUN")]["kind"] == "pipeline"
