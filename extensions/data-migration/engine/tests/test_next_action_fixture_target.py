"""Fixture-target test (charter non-negotiable) for ``next_action``.

Exercises the shipped resolver against the *real* reference
``contracts/migration-phases.yaml`` authored for the ``adev-migrations-eval`` fixture
(legacy CSV pipeline -> dbt+DuckDB). For the fixture entity
``transformation_pipeline:order_summary`` stamped to a known phase, ``next_action`` MUST
return the contract's expected driver + kind with the entity tokens substituted, and a
terminal-phase entity MUST resolve to ``status: terminal``.
"""

import json
import shutil
from pathlib import Path

import next_action
from lifecycle_log import append_transition

REPO_ROOT = Path(__file__).resolve().parents[4]
EXT_ROOT = REPO_ROOT / "extensions/data-migration"
CONTRACT = EXT_ROOT / "contracts/migration-phases.yaml"

_ENTITY = "transformation_pipeline:order_summary"
_SLUG = "order_summary"


def _stage(tmp_path):
    """Stage the real reference contract under a project-root the path guard accepts.

    The path-safety guard requires the contract + log-dir be descendants of
    project-root, so we copy the *real* reference contract verbatim into ``tmp_path``
    and use that as the root. This exercises the shipped contract's content (the
    fixture-target obligation) without writing test logs into the source tree.
    """
    dest = tmp_path / "contracts" / "migration-phases.yaml"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(CONTRACT, dest)
    log_dir = tmp_path / "lifecycle-state"
    log_dir.mkdir(parents=True, exist_ok=True)
    return dest, log_dir


def test_fixture_ready_resolves_expected_driver(tmp_path, capsys):
    contract, log_dir = _stage(tmp_path)
    log = log_dir / f"{_SLUG}.jsonl"
    # Stamp the fixture entity to MODEL; the successor is GENERATE.
    append_transition(tmp_path, log, entity=_ENTITY, from_="P_UNKNOWN", to="MODEL")

    code = next_action.main([
        "--project-root", str(tmp_path),
        "--log-dir", str(log_dir),
        "--contract", str(contract),
        "--entity", _ENTITY,
    ])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "ready"
    assert out["entity"] == _ENTITY
    assert out["current_phase"] == "MODEL"
    assert out["next_phase"] == "GENERATE"
    # Reference contract's GENERATE driver.
    assert out["driver"] == "generate_target"
    assert out["driver_kind"] == "skill"
    # {entity}/{slug} substituted; no placeholder remains; argv list (shell=False).
    assert out["command"] == ["migrate", "generate", "dbt", _ENTITY, _SLUG]
    assert all("{" not in tok and "}" not in tok for tok in out["command"])


def test_fixture_terminal_phase(tmp_path, capsys):
    contract, log_dir = _stage(tmp_path)
    log = log_dir / f"{_SLUG}.jsonl"
    # TEST is the terminal phase of the reference transformation_pipeline enum.
    append_transition(tmp_path, log, entity=_ENTITY, from_="P_UNKNOWN", to="TEST")

    code = next_action.main([
        "--project-root", str(tmp_path),
        "--log-dir", str(log_dir),
        "--contract", str(contract),
        "--entity", _ENTITY,
    ])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "terminal"
    assert out["entity"] == _ENTITY
    assert out["current_phase"] == "TEST"
    assert out["next_phase"] is None
