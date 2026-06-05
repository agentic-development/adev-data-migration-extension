"""Schema-shape checks for the profile's YAML config files.

Every YAML file the profile ships must parse and satisfy adev's domain-config schema shape so
``adev extension install`` copies it without warning. These cases are seeded under their
authoring tasks (Task 4: gates + verification; Task 5: gate-config + test-config) and the
"all five parse" completeness sweep is finalized in Task 6.

Resolves the profile dir directly so the cases run standalone before the shared conftest exists.
"""

from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[4]
PROFILE_DIR = REPO_ROOT / "extensions/data-migration/domain"

# The five structured (YAML) config files the profile ships.
YAML_FILES = [
    "reviewers.yaml",
    "gates.yaml",
    "verification.yaml",
    "gate-config.yaml",
    "test-config.yaml",
]


def _load(name: str):
    return yaml.safe_load((PROFILE_DIR / name).read_text(encoding="utf-8"))


# ── Completeness sweep (finalized in Task 6): all five YAML files parse ─────


@pytest.mark.parametrize("name", YAML_FILES)
def test_yaml_file_parses_to_mapping(name):
    path = PROFILE_DIR / name
    assert path.is_file(), f"{name} missing from the profile"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict) and data, f"{name} must parse to a non-empty mapping"


# ── Task 4: gates.yaml + verification.yaml ─────────────────────────────────


def test_gates_yaml_shape():
    data = _load("gates.yaml")
    assert isinstance(data, dict) and isinstance(data.get("gates"), list) and data["gates"], (
        "gates.yaml must declare a non-empty `gates` list"
    )
    for gate in data["gates"]:
        for field in ["id", "description", "command", "severity", "tier"]:
            assert field in gate, f"gate {gate.get('id')!r} missing required field: {field!r}"
        assert isinstance(gate["command"], list) and gate["command"], (
            f"gate {gate['id']!r}: command must be a non-empty argv list"
        )
        assert gate["severity"] in {"error", "warning"}, (
            f"gate {gate['id']!r}: severity must be error|warning"
        )
        assert gate["tier"] in {"fast", "integration", "e2e"}, (
            f"gate {gate['id']!r}: tier must be fast|integration|e2e"
        )


def test_verification_yaml_shape():
    data = _load("verification.yaml")
    assert isinstance(data, dict), "verification.yaml must be a mapping"
    for field in ["type", "trigger_patterns", "tool"]:
        assert field in data, f"verification.yaml missing required field: {field!r}"
    assert isinstance(data["trigger_patterns"], list) and data["trigger_patterns"], (
        "verification.yaml trigger_patterns must be a non-empty list"
    )


# ── Task 5: gate-config.yaml + test-config.yaml ────────────────────────────


def test_gate_config_yaml_shape():
    data = _load("gate-config.yaml")
    assert isinstance(data, dict), "gate-config.yaml must be a mapping"
    for field in ["file_exclusions", "bash_passthrough"]:
        assert isinstance(data.get(field), list) and data[field], (
            f"gate-config.yaml {field!r} must be a non-empty list"
        )


def test_test_config_yaml_shape():
    data = _load("test-config.yaml")
    assert isinstance(data, dict), "test-config.yaml must be a mapping"
    assert isinstance(data.get("permitted_tools"), list) and data["permitted_tools"], (
        "test-config.yaml permitted_tools must be a non-empty list"
    )
    assert isinstance(data.get("max_test_file_size"), int) and data["max_test_file_size"] > 0, (
        "test-config.yaml max_test_file_size must be a positive integer"
    )
    assert isinstance(data.get("skip_patterns"), list) and data["skip_patterns"], (
        "test-config.yaml skip_patterns must be a non-empty list"
    )
