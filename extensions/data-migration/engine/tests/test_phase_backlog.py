"""``phase_backlog`` CLI tests: the ordered remaining phase chain + length for a
single entity, the P_UNKNOWN (no events) full-chain case, the terminal empty chain,
and idempotent byte-identical reads.

Driven through ``main([...])`` against a scratch lifecycle log (no backend needed —
backlog is a single-entity read off the contract + the entity's current phase).
"""

import json

import phase_backlog
from lifecycle_log import append_transition


def _contract(tmp_path):
    p = tmp_path / "contracts" / "migration-phases.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        "schema: migration-phases@1\n"
        "entity_types:\n"
        "  transformation_pipeline:\n"
        "    phases:\n"
        "      - name: MODEL\n"
        "        driver: {name: model, kind: skill, command: ['migrate','model','{slug}']}\n"
        "      - name: GENERATE\n"
        "        driver: {name: gen, kind: skill, command: ['migrate','gen','{slug}']}\n"
        "      - name: BUILD\n"
        "        driver: {name: build, kind: cli, command: ['dbt','build','{slug}']}\n"
        "      - name: TEST\n"
        "        driver: {name: test, kind: cli, command: ['dbt','test','{slug}']}\n",
        encoding="utf-8",
    )
    return p


def _log_dir(tmp_path):
    d = tmp_path / "lifecycle-state"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _stamp(tmp_path, log_dir, entity, to):
    slug = entity.split(":", 1)[1]
    append_transition(tmp_path, log_dir / f"{slug}.jsonl", entity=entity, from_="P_UNKNOWN", to=to)


def _run(tmp_path, contract, log_dir, entity, capsys):
    code = phase_backlog.main([
        "--project-root", str(tmp_path),
        "--contract", str(contract),
        "--log-dir", str(log_dir),
        "--entity", entity,
    ])
    return code, json.loads(capsys.readouterr().out)


_E = "transformation_pipeline:order_summary"


def test_mid_enum_remaining_chain(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    _stamp(tmp_path, log_dir, _E, "GENERATE")

    code, out = _run(tmp_path, contract, log_dir, _E, capsys)
    assert code == 0
    assert out["entity"] == _E
    assert out["remaining"] == ["BUILD", "TEST"]
    assert out["length"] == 2


def test_unknown_phase_full_chain(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    # No events → P_UNKNOWN → full ordered enum.
    code, out = _run(tmp_path, contract, log_dir, _E, capsys)
    assert code == 0
    assert out["remaining"] == ["MODEL", "GENERATE", "BUILD", "TEST"]
    assert out["length"] == 4


def test_terminal_empty_chain(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    _stamp(tmp_path, log_dir, _E, "TEST")  # terminal

    code, out = _run(tmp_path, contract, log_dir, _E, capsys)
    assert code == 0
    assert out["remaining"] == []
    assert out["length"] == 0


def test_idempotent_byte_identical(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    _stamp(tmp_path, log_dir, _E, "MODEL")

    phase_backlog.main([
        "--project-root", str(tmp_path), "--contract", str(contract),
        "--log-dir", str(log_dir), "--entity", _E,
    ])
    first = capsys.readouterr().out
    phase_backlog.main([
        "--project-root", str(tmp_path), "--contract", str(contract),
        "--log-dir", str(log_dir), "--entity", _E,
    ])
    second = capsys.readouterr().out
    assert first == second
