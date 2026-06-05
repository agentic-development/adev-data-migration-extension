"""CLI tests for ``probe_phase`` — the read-only source-of-truth probe runner.

Runs a phase's declared ``probe`` (``shell=False`` per SEC-DR-1) under a wall-clock
timeout and maps ``reached_when`` to the engine exit-code convention:
reached → 0, not-reached → 1, named error → 2, not-probeable → 3. Never writes the log.
"""

import json

import probe_phase

# A contract exercising: a probe-less phase (MODEL → not-probeable/exit 3), an
# exit_zero cli probe (BUILD), a stdout_json_true cli probe (CHECK), and a kind:none
# probe (PUBLISH → not-probeable). Probe commands are deterministic stub argv so the
# test does not depend on any fixture binary.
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
          command: ["dbt", "build", "{entity}"]
      - name: BREAK
        probe:
          kind: cli
          command: ["false"]
          reached_when: exit_zero
        driver:
          name: build_break
          kind: cli
          command: ["dbt", "build", "{entity}"]
      - name: CHECK
        probe:
          kind: cli
          command: ["printf", "true"]
          reached_when: stdout_json_true
        driver:
          name: check_target
          kind: cli
          command: ["dbt", "test", "{entity}"]
      - name: PUBLISH
        probe:
          kind: none
        driver:
          name: publish_target
          kind: cli
          command: ["publish", "{entity}"]
"""


def _write_contract(tmp_path):
    contract = tmp_path / "migration-phases.yaml"
    contract.write_text(CONTRACT_YAML, encoding="utf-8")
    return contract


def _run(tmp_path, contract, entity, phase, *extra):
    argv = [
        "--project-root", str(tmp_path),
        "--contract", str(contract),
        "--entity", entity,
        "--phase", phase,
        *extra,
    ]
    return probe_phase.main(argv)


def test_exit_zero_reached_returns_0(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(tmp_path, contract, "transformation_pipeline:order_summary", "BUILD")
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["reached"] is True
    assert summary["status"] == "reached"


def test_exit_nonzero_not_reached_returns_1(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(tmp_path, contract, "transformation_pipeline:order_summary", "BREAK")
    assert code == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary["reached"] is False
    assert summary["status"] == "not-reached"


def test_stdout_json_true_reached_returns_0(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(tmp_path, contract, "transformation_pipeline:order_summary", "CHECK")
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["reached"] is True


def test_probe_kind_none_is_not_probeable_exit_3(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(tmp_path, contract, "transformation_pipeline:order_summary", "PUBLISH")
    assert code == 3
    summary = json.loads(capsys.readouterr().out)
    assert summary["reached"] is None
    assert summary["status"] == "not-probeable"


def test_no_probe_is_not_probeable_exit_3(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(tmp_path, contract, "transformation_pipeline:order_summary", "MODEL")
    assert code == 3
    summary = json.loads(capsys.readouterr().out)
    assert summary["status"] == "not-probeable"


def test_unknown_phase_exit_2(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(tmp_path, contract, "transformation_pipeline:order_summary", "NOSUCH")
    assert code == 2
    assert capsys.readouterr().err.startswith("UNKNOWN_PHASE:")


def test_unknown_entity_type_exit_2(tmp_path, capsys):
    contract = _write_contract(tmp_path)
    code = _run(tmp_path, contract, "no_such_type:order_summary", "BUILD")
    assert code == 2
    assert capsys.readouterr().err.startswith("UNKNOWN_ENTITY_TYPE:")


def test_probe_exec_error_on_missing_binary_exit_2(tmp_path, capsys):
    """A probe command pointing at a nonexistent binary surfaces PROBE_EXEC_ERROR."""
    bad_contract = tmp_path / "bad.yaml"
    bad_contract.write_text(
        "schema: migration-phases@1\n"
        "entity_types:\n"
        "  transformation_pipeline:\n"
        "    phases:\n"
        "      - name: BUILD\n"
        "        probe:\n"
        "          kind: cli\n"
        "          command: [\"this_binary_does_not_exist_xyzzy\"]\n"
        "          reached_when: exit_zero\n"
        "        driver:\n"
        "          name: d\n"
        "          kind: cli\n"
        "          command: [\"x\"]\n",
        encoding="utf-8",
    )
    code = _run(tmp_path, bad_contract, "transformation_pipeline:order_summary", "BUILD")
    assert code == 2
    assert capsys.readouterr().err.startswith("PROBE_EXEC_ERROR:")


def test_timeout_surfaces_probe_exec_error_exit_2(tmp_path, capsys):
    timeout_contract = tmp_path / "to.yaml"
    timeout_contract.write_text(
        "schema: migration-phases@1\n"
        "entity_types:\n"
        "  transformation_pipeline:\n"
        "    phases:\n"
        "      - name: BUILD\n"
        "        probe:\n"
        "          kind: cli\n"
        "          command: [\"sleep\", \"5\"]\n"
        "          reached_when: exit_zero\n"
        "        driver:\n"
        "          name: d\n"
        "          kind: cli\n"
        "          command: [\"x\"]\n",
        encoding="utf-8",
    )
    code = _run(
        tmp_path, timeout_contract, "transformation_pipeline:order_summary", "BUILD",
        "--probe-timeout", "1",
    )
    assert code == 2
    assert capsys.readouterr().err.startswith("PROBE_EXEC_ERROR:")


def test_path_escape_on_contract_exit_2(tmp_path, capsys):
    argv = [
        "--project-root", str(tmp_path),
        "--contract", "../escape.yaml",
        "--entity", "transformation_pipeline:order_summary",
        "--phase", "BUILD",
    ]
    code = probe_phase.main(argv)
    assert code == 2
    assert capsys.readouterr().err.startswith("PATH_ESCAPE:")


def test_token_substitution_into_probe_command(tmp_path, capsys):
    """{entity}/{slug}/{entity_type} tokens are substituted positionally into argv."""
    contract = tmp_path / "sub.yaml"
    # `printf %s {slug}` echoes the slug as stdout; assert reached via stdout_json_true
    # only when the slug is the JSON literal `true` would be brittle — instead use
    # exit_zero with `test {slug} = order_summary` to prove substitution occurred.
    contract.write_text(
        "schema: migration-phases@1\n"
        "entity_types:\n"
        "  transformation_pipeline:\n"
        "    phases:\n"
        "      - name: BUILD\n"
        "        probe:\n"
        "          kind: cli\n"
        "          command: [\"test\", \"{slug}\", \"=\", \"order_summary\"]\n"
        "          reached_when: exit_zero\n"
        "        driver:\n"
        "          name: d\n"
        "          kind: cli\n"
        "          command: [\"x\"]\n",
        encoding="utf-8",
    )
    code = _run(tmp_path, contract, "transformation_pipeline:order_summary", "BUILD")
    assert code == 0  # substitution put the real slug in → `test order_summary = order_summary`
