"""CLI tests for ``stamp`` — the single writer of a phase transition.

Validates ``(entity, from, to[, evidence][, blocker_reason])`` against the contract,
atomically appends one ``phase_transition`` event, emits a JSON summary on stdout, and
follows the engine-wide exit-code convention. Every failure emits a named code, exits
non-zero, and writes nothing.
"""

import json

import stamp

CONTRACT_YAML = """\
schema: migration-phases@1
entity_types:
  transformation_pipeline:
    phases:
      - name: MODEL
        driver:
          name: model_shape
          kind: skill
          command: ["migrate", "model", "{entity}"]
      - name: BUILD
        probe:
          kind: cli
          command: ["true"]
          reached_when: exit_zero
        driver:
          name: build_target
          kind: cli
          command: ["dbt", "build", "--select", "{entity}"]
"""


def _write_contract(tmp_path):
    contract = tmp_path / "migration-phases.yaml"
    contract.write_text(CONTRACT_YAML, encoding="utf-8")
    return contract


def _run(tmp_path, contract, *extra):
    argv = [
        "--project-root", str(tmp_path),
        "--contract", str(contract),
        "--log-dir", str(tmp_path / "lifecycle-state"),
        *extra,
    ]
    return stamp.main(argv)


def _capture(capsys):
    out = capsys.readouterr()
    return out


def test_happy_path_appends_one_line_exit_zero(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(
        tmp_path, contract,
        "--entity", "transformation_pipeline:order_summary",
        "--from", "P_UNKNOWN", "--to", "MODEL",
    )
    assert code == 0
    out = _capture(capsys)
    summary = json.loads(out.out)
    assert summary["ok"] is True
    assert summary["entity"] == "transformation_pipeline:order_summary"
    assert summary["to"] == "MODEL"

    log = tmp_path / "lifecycle-state" / "order_summary.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    ev = json.loads(lines[0])
    assert ev["to"] == "MODEL"
    assert ev["entity"] == "transformation_pipeline:order_summary"


def test_unknown_phase_exit_2_nothing_appended(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(
        tmp_path, contract,
        "--entity", "transformation_pipeline:order_summary",
        "--from", "P_UNKNOWN", "--to", "DEPLOY",  # not declared
    )
    assert code == 2
    err = _capture(capsys).err
    assert err.startswith("UNKNOWN_PHASE:")
    assert "transformation_pipeline" in err
    log = tmp_path / "lifecycle-state" / "order_summary.jsonl"
    assert not log.exists()


def test_unknown_from_phase_exit_2(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(
        tmp_path, contract,
        "--entity", "transformation_pipeline:order_summary",
        "--from", "BOGUS", "--to", "MODEL",
    )
    assert code == 2
    assert _capture(capsys).err.startswith("UNKNOWN_PHASE:")


def test_p_unknown_from_is_allowed(tmp_path, capsys):
    """P_UNKNOWN is the sentinel start state and is always a valid `from`."""
    contract = _write_contract(tmp_path)
    code = _run(
        tmp_path, contract,
        "--entity", "transformation_pipeline:order_summary",
        "--from", "P_UNKNOWN", "--to", "MODEL",
    )
    assert code == 0


def test_unknown_entity_type_exit_2(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(
        tmp_path, contract,
        "--entity", "no_such_type:order_summary",
        "--from", "P_UNKNOWN", "--to", "MODEL",
    )
    assert code == 2
    err = _capture(capsys).err
    assert err.startswith("UNKNOWN_ENTITY_TYPE:")
    assert "no_such_type" in err


def test_evidence_too_large_exit_2_nothing_appended(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    big = json.dumps({"blob": "x" * 5000})
    code = _run(
        tmp_path, contract,
        "--entity", "transformation_pipeline:order_summary",
        "--from", "P_UNKNOWN", "--to", "MODEL",
        "--evidence", big,
    )
    assert code == 2
    assert _capture(capsys).err.startswith("EVIDENCE_TOO_LARGE:")
    assert not (tmp_path / "lifecycle-state" / "order_summary.jsonl").exists()


def test_invalid_evidence_non_printable_exit_2(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    bad = json.dumps({"ctrl": "bad" + chr(7) + "value"})  # embedded BEL control char
    code = _run(
        tmp_path, contract,
        "--entity", "transformation_pipeline:order_summary",
        "--from", "P_UNKNOWN", "--to", "MODEL",
        "--evidence", bad,
    )
    assert code == 2
    assert _capture(capsys).err.startswith("INVALID_EVIDENCE:")


def test_malformed_evidence_json_exit_2(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(
        tmp_path, contract,
        "--entity", "transformation_pipeline:order_summary",
        "--from", "P_UNKNOWN", "--to", "MODEL",
        "--evidence", "{not json",
    )
    assert code == 2
    assert _capture(capsys).err.startswith("INVALID_EVIDENCE:")


def test_path_escape_exit_2(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    # --log-dir escaping the project root → PATH_ESCAPE before any write.
    argv = [
        "--project-root", str(tmp_path),
        "--contract", str(contract),
        "--log-dir", "../escape",
        "--entity", "transformation_pipeline:order_summary",
        "--from", "P_UNKNOWN", "--to", "MODEL",
    ]
    code = stamp.main(argv)
    assert code == 2
    assert _capture(capsys).err.startswith("PATH_ESCAPE:")


def test_evidence_accepted_and_recorded(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(
        tmp_path, contract,
        "--entity", "transformation_pipeline:order_summary",
        "--from", "P_UNKNOWN", "--to", "MODEL",
        "--evidence", json.dumps({"rows": 7}),
    )
    assert code == 0
    log = tmp_path / "lifecycle-state" / "order_summary.jsonl"
    ev = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert ev["evidence"] == {"rows": 7}
