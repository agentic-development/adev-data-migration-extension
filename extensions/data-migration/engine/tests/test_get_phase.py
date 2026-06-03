"""CLI tests for ``get_phase`` — the entity-filtered current-phase read.

Read-only: resolves the entity's last ``to`` (or ``P_UNKNOWN``) from the lifecycle log,
emits a JSON summary on stdout, surfaces a counted ``skipped[]`` with a stderr warning
for malformed historical lines, and never writes.
"""

import json

import get_phase
from lifecycle_log import append_transition


def _run(tmp_path, *extra):
    argv = [
        "--project-root", str(tmp_path),
        "--log-dir", str(tmp_path / "lifecycle-state"),
        *extra,
    ]
    return get_phase.main(argv)


def _seed(tmp_path):
    d = tmp_path / "lifecycle-state"
    d.mkdir(parents=True, exist_ok=True)
    return d


def test_returns_last_to_exit_zero(tmp_path, capsys):
    d = _seed(tmp_path)
    log = d / "order_summary.jsonl"
    append_transition(tmp_path, log, entity="transformation_pipeline:order_summary",
                      from_="P_UNKNOWN", to="MODEL")
    append_transition(tmp_path, log, entity="transformation_pipeline:order_summary",
                      from_="MODEL", to="GENERATE")
    code = _run(tmp_path, "--entity", "transformation_pipeline:order_summary")
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["phase"] == "GENERATE"
    assert summary["entity"] == "transformation_pipeline:order_summary"
    assert summary["skipped"] == []


def test_no_events_returns_p_unknown(tmp_path, capsys):
    _seed(tmp_path)
    code = _run(tmp_path, "--entity", "transformation_pipeline:order_summary")
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["phase"] == "P_UNKNOWN"


def test_missing_log_returns_p_unknown(tmp_path, capsys):
    # No lifecycle-state dir created at all.
    code = _run(tmp_path, "--entity", "transformation_pipeline:order_summary")
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["phase"] == "P_UNKNOWN"


def test_entity_filter_isolation(tmp_path, capsys):
    d = _seed(tmp_path)
    log = d / "orders.jsonl"
    append_transition(tmp_path, log, entity="ingestion_pipeline:orders",
                      from_="P_UNKNOWN", to="ENUMERATE")
    append_transition(tmp_path, log, entity="transformation_pipeline:orders",
                      from_="P_UNKNOWN", to="MODEL")
    append_transition(tmp_path, log, entity="ingestion_pipeline:orders",
                      from_="ENUMERATE", to="LOAD")
    code = _run(tmp_path, "--entity", "ingestion_pipeline:orders")
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    # Never returns the transformation entity's MODEL.
    assert summary["phase"] == "LOAD"


def test_malformed_historical_line_counted_with_warning(tmp_path, capsys):
    d = _seed(tmp_path)
    log = d / "orders.jsonl"
    log.write_text("garbage not json\n", encoding="utf-8")
    append_transition(tmp_path, log, entity="t:orders", from_="P_UNKNOWN", to="MODEL")
    append_transition(tmp_path, log, entity="t:orders", from_="MODEL", to="GENERATE")
    code = _run(tmp_path, "--entity", "t:orders")
    assert code == 0  # tolerated corruption: still exits 0
    out = capsys.readouterr()
    summary = json.loads(out.out)
    assert summary["phase"] == "GENERATE"
    assert summary["skipped"] == [1]
    # A warning is surfaced (never a bare silent skip).
    assert out.err.strip() != ""


def test_malformed_resolved_last_line_exit_2(tmp_path, capsys):
    d = _seed(tmp_path)
    log = d / "orders.jsonl"
    append_transition(tmp_path, log, entity="t:orders", from_="P_UNKNOWN", to="MODEL")
    with log.open("a", encoding="utf-8") as fh:
        fh.write("{torn record\n")
    code = _run(tmp_path, "--entity", "t:orders")
    assert code == 2
    assert capsys.readouterr().err.startswith("LOG_LAST_LINE_CORRUPT:")


def test_path_escape_exit_2(tmp_path, capsys):
    argv = [
        "--project-root", str(tmp_path),
        "--log-dir", "../escape",
        "--entity", "t:orders",
    ]
    code = get_phase.main(argv)
    assert code == 2
    assert capsys.readouterr().err.startswith("PATH_ESCAPE:")


def test_does_not_write(tmp_path, capsys):
    d = _seed(tmp_path)
    log = d / "orders.jsonl"
    append_transition(tmp_path, log, entity="t:orders", from_="P_UNKNOWN", to="MODEL")
    before = log.read_bytes()
    _run(tmp_path, "--entity", "t:orders")
    assert log.read_bytes() == before