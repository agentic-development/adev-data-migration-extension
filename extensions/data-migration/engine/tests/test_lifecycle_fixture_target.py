"""Fixture-target round-trip (charter non-negotiable, inherited by all specs).

Assembles a stamp -> get_phase -> probe round-trip on the fixture entity
``transformation_pipeline:order_summary`` against the SHIPPED reference
``contracts/migration-phases.yaml`` and a scratch ``tmp_path`` lifecycle log, invoking
the three CLIs' ``main`` entry points. No production code lives here — it proves the
three operations wire together over the real contract shape.

The reference contract's BUILD probe command (``migrate probe built {slug}``) targets a
fixture-specific binary that does not exist in this repo's test env. To exercise the
``reached_when: exit_zero`` wiring end-to-end deterministically, the test copies the
reference contract and rewrites only BUILD's probe ``command`` to a stub (``["true"]``
/ ``["false"]``) — the goal is to exercise reached_when resolution over the real
contract structure, not the fixture's project-specific probe binary.
"""

import json
from pathlib import Path

import yaml

import get_phase
import probe_phase
import stamp

REPO_ROOT = Path(__file__).resolve().parents[4]
REF_CONTRACT = REPO_ROOT / "extensions/data-migration/contracts/migration-phases.yaml"

ENTITY = "transformation_pipeline:order_summary"


def _stub_build_probe(reference: Path, dest: Path, stub_argv):
    """Copy the reference contract, rewriting BUILD's probe command to ``stub_argv``."""
    data = yaml.safe_load(reference.read_text(encoding="utf-8"))
    for phase in data["entity_types"]["transformation_pipeline"]["phases"]:
        if phase["name"] == "BUILD":
            phase["probe"]["command"] = list(stub_argv)
    dest.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return dest


def _stamp(tmp_path, contract, frm, to):
    return stamp.main([
        "--project-root", str(tmp_path),
        "--contract", str(contract),
        "--log-dir", str(tmp_path / "lifecycle-state"),
        "--entity", ENTITY, "--from", frm, "--to", to,
    ])


def _get_phase(tmp_path, capsys):
    code = get_phase.main([
        "--project-root", str(tmp_path),
        "--log-dir", str(tmp_path / "lifecycle-state"),
        "--entity", ENTITY,
    ])
    out = json.loads(capsys.readouterr().out)
    return code, out["phase"]


def _probe(tmp_path, contract, phase):
    return probe_phase.main([
        "--project-root", str(tmp_path),
        "--contract", str(contract),
        "--entity", ENTITY, "--phase", phase,
    ])


def test_fixture_target_round_trip(tmp_path, capsys):
    contract = _stub_build_probe(REF_CONTRACT, tmp_path / "contract.yaml", ["true"])

    # 1. get_phase on the empty scratch log → P_UNKNOWN.
    code, phase = _get_phase(tmp_path, capsys)
    assert code == 0 and phase == "P_UNKNOWN"

    # 2. stamp P_UNKNOWN → MODEL (a declared phase) → exit 0, one line appended.
    assert _stamp(tmp_path, contract, "P_UNKNOWN", "MODEL") == 0
    capsys.readouterr()  # drain stamp's JSON summary
    log = tmp_path / "lifecycle-state" / "order_summary.jsonl"
    assert len(log.read_text(encoding="utf-8").splitlines()) == 1

    # 3. get_phase → MODEL.
    code, phase = _get_phase(tmp_path, capsys)
    assert code == 0 and phase == "MODEL"

    # 4. probe_phase on MODEL (no probe in the reference contract) → not-probeable exit 3.
    assert _probe(tmp_path, contract, "MODEL") == 3
    assert json.loads(capsys.readouterr().out)["status"] == "not-probeable"

    # 5. probe_phase on BUILD (probe.kind: cli, reached_when: exit_zero), stub = `true`
    #    → reached exit 0. Verifies reached_when wiring end-to-end over the real shape.
    assert _probe(tmp_path, contract, "BUILD") == 0
    assert json.loads(capsys.readouterr().out)["reached"] is True

    # 6. stamp an UNDECLARED phase for transformation_pipeline → UNKNOWN_PHASE exit 2,
    #    and the scratch log is byte-unchanged.
    before = log.read_bytes()
    assert _stamp(tmp_path, contract, "MODEL", "DEPLOY") == 2
    assert capsys.readouterr().err.startswith("UNKNOWN_PHASE:")
    assert log.read_bytes() == before


def test_fixture_target_build_not_reached_path(tmp_path, capsys):
    """The not-reached branch: a `false` stub on BUILD's exit_zero probe → exit 1."""
    contract = _stub_build_probe(REF_CONTRACT, tmp_path / "contract.yaml", ["false"])
    assert _stamp(tmp_path, contract, "P_UNKNOWN", "MODEL") == 0
    capsys.readouterr()
    code = _probe(tmp_path, contract, "BUILD")
    assert code == 1
    assert json.loads(capsys.readouterr().out)["status"] == "not-reached"
