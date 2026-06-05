"""Unit tests for the lifecycle-log error substrate and reader/writer library.

Covers (per lifecycle-log-and-phase-reads.spec.md):
  * lifecycle_errors named-code constants + LifecycleError rendering (Task 1).
  * lifecycle_log append/read round-trips, entity-filter isolation, malformed-line
    skipped[] accounting, last-line-corrupt escalation, and evidence bounding (Task 2).
"""

# ---------------------------------------------------------------------------
# Task 1: lifecycle_errors named codes
# ---------------------------------------------------------------------------


def test_lifecycle_error_codes_exist_and_render():
    from lifecycle_errors import (
        LifecycleError,
        UNKNOWN_PHASE,
        UNKNOWN_ENTITY_TYPE,
        EVIDENCE_TOO_LARGE,
        INVALID_EVIDENCE,
        LOG_APPEND_ERROR,
        LOG_LAST_LINE_CORRUPT,
        PROBE_EXEC_ERROR,
    )

    # Each constant's value equals its identifier so the rendered form is greppable.
    assert UNKNOWN_PHASE == "UNKNOWN_PHASE"
    assert UNKNOWN_ENTITY_TYPE == "UNKNOWN_ENTITY_TYPE"
    assert EVIDENCE_TOO_LARGE == "EVIDENCE_TOO_LARGE"
    assert INVALID_EVIDENCE == "INVALID_EVIDENCE"
    assert LOG_APPEND_ERROR == "LOG_APPEND_ERROR"
    assert LOG_LAST_LINE_CORRUPT == "LOG_LAST_LINE_CORRUPT"
    assert PROBE_EXEC_ERROR == "PROBE_EXEC_ERROR"

    # LifecycleError renders as CODE:message and carries a default exit code of 2.
    err = LifecycleError("X", "y")
    assert str(err) == "X:y"
    assert err.code == "X"
    assert err.message == "y"
    assert err.exit_code == 2

    # exit_code is overridable (e.g. probe not-probeable surfaces a distinct code).
    assert LifecycleError("Z", "m", exit_code=3).exit_code == 3


# ---------------------------------------------------------------------------
# Task 2: lifecycle_log reader/writer library
# ---------------------------------------------------------------------------

import json  # noqa: E402

import pytest  # noqa: E402


def _read_lines(path):
    return path.read_text(encoding="utf-8").splitlines()


def test_append_then_read_round_trip(tmp_path):
    from lifecycle_log import append_transition, iter_events, last_transition

    log = tmp_path / "orders.jsonl"
    append_transition(
        tmp_path, log, entity="ingestion_pipeline:orders", from_="P_UNKNOWN", to="ENUMERATE"
    )
    events, skipped = iter_events(tmp_path, log, "ingestion_pipeline:orders")
    assert skipped == []
    assert len(events) == 1
    ev = events[0]
    assert ev["entity"] == "ingestion_pipeline:orders"
    assert ev["event_type"] == "phase_transition"
    assert ev["from"] == "P_UNKNOWN"
    assert ev["to"] == "ENUMERATE"
    # ISO-8601 UTC timestamp.
    assert ev["ts"].endswith("+00:00") or ev["ts"].endswith("Z")

    last = last_transition(tmp_path, log, "ingestion_pipeline:orders")
    assert last is not None
    assert last["to"] == "ENUMERATE"


def test_append_is_single_atomic_line(tmp_path):
    from lifecycle_log import append_transition

    log = tmp_path / "orders.jsonl"
    append_transition(tmp_path, log, entity="t:orders", from_="A", to="B")
    append_transition(tmp_path, log, entity="t:orders", from_="B", to="C")
    lines = _read_lines(log)
    assert len(lines) == 2
    # Each line is independently valid JSON (no torn record).
    for line in lines:
        json.loads(line)


def test_last_transition_returns_latest(tmp_path):
    from lifecycle_log import append_transition, last_transition

    log = tmp_path / "orders.jsonl"
    append_transition(tmp_path, log, entity="t:orders", from_="P_UNKNOWN", to="MODEL")
    append_transition(tmp_path, log, entity="t:orders", from_="MODEL", to="GENERATE")
    last = last_transition(tmp_path, log, "t:orders")
    assert last["to"] == "GENERATE"


def test_entity_filter_isolation(tmp_path):
    """A read for entity A never returns B's events, even co-mingled in one file."""
    from lifecycle_log import append_transition, iter_events, last_transition

    log = tmp_path / "orders.jsonl"
    # Two entity types intentionally share one orders.jsonl (spec: shared slug).
    append_transition(
        tmp_path, log, entity="ingestion_pipeline:orders", from_="P_UNKNOWN", to="ENUMERATE"
    )
    append_transition(
        tmp_path, log, entity="transformation_pipeline:orders", from_="P_UNKNOWN", to="MODEL"
    )
    append_transition(
        tmp_path, log, entity="ingestion_pipeline:orders", from_="ENUMERATE", to="LOAD"
    )

    ing_events, _ = iter_events(tmp_path, log, "ingestion_pipeline:orders")
    assert [e["to"] for e in ing_events] == ["ENUMERATE", "LOAD"]
    # Never returns the transformation entity's MODEL.
    assert all(e["entity"] == "ingestion_pipeline:orders" for e in ing_events)

    assert last_transition(tmp_path, log, "ingestion_pipeline:orders")["to"] == "LOAD"
    assert last_transition(tmp_path, log, "transformation_pipeline:orders")["to"] == "MODEL"


def test_malformed_historical_line_is_counted_not_silently_skipped(tmp_path):
    """A malformed *historical* line is counted in skipped[]; the read still succeeds."""
    from lifecycle_log import append_transition, iter_events, last_transition

    log = tmp_path / "orders.jsonl"
    # Line 1: malformed garbage (historical).
    log.write_text("this is not json\n", encoding="utf-8")
    # Lines 2 and 3: valid transitions for the entity.
    append_transition(tmp_path, log, entity="t:orders", from_="P_UNKNOWN", to="MODEL")
    append_transition(tmp_path, log, entity="t:orders", from_="MODEL", to="GENERATE")

    events, skipped = iter_events(tmp_path, log, "t:orders")
    assert skipped == [1]  # 1-based line number of the malformed line.
    assert [e["to"] for e in events] == ["MODEL", "GENERATE"]
    # The resolved last line is valid → no escalation.
    assert last_transition(tmp_path, log, "t:orders")["to"] == "GENERATE"


def test_malformed_resolved_last_line_escalates(tmp_path):
    """A malformed line in the resolved-last position raises LOG_LAST_LINE_CORRUPT."""
    from lifecycle_errors import LOG_LAST_LINE_CORRUPT, LifecycleError
    from lifecycle_log import append_transition, last_transition

    log = tmp_path / "orders.jsonl"
    append_transition(tmp_path, log, entity="t:orders", from_="P_UNKNOWN", to="MODEL")
    # Append a corrupt final line (would-be last physical line).
    with log.open("a", encoding="utf-8") as fh:
        fh.write("{not valid json at all\n")

    with pytest.raises(LifecycleError) as exc:
        last_transition(tmp_path, log, "t:orders")
    assert exc.value.code == LOG_LAST_LINE_CORRUPT
    assert exc.value.exit_code == 2


def test_missing_log_reads_as_empty(tmp_path):
    """A read against a log that does not yet exist returns no events (P_UNKNOWN upstream)."""
    from lifecycle_log import iter_events, last_transition

    log = tmp_path / "nope.jsonl"
    events, skipped = iter_events(tmp_path, log, "t:orders")
    assert events == []
    assert skipped == []
    assert last_transition(tmp_path, log, "t:orders") is None


def test_validate_evidence_accepts_small_printable(tmp_path):
    from lifecycle_log import validate_evidence

    # Returns normally (no raise) for a small printable object.
    validate_evidence({"rows": 42, "note": "landed ok"})


def test_validate_evidence_rejects_oversized(tmp_path):
    from lifecycle_errors import EVIDENCE_TOO_LARGE, LifecycleError
    from lifecycle_log import validate_evidence

    big = {"blob": "x" * 5000}  # serialized > 4096 bytes
    with pytest.raises(LifecycleError) as exc:
        validate_evidence(big)
    assert exc.value.code == EVIDENCE_TOO_LARGE
    assert exc.value.exit_code == 2


def test_validate_evidence_rejects_non_printable(tmp_path):
    from lifecycle_errors import INVALID_EVIDENCE, LifecycleError
    from lifecycle_log import validate_evidence

    with pytest.raises(LifecycleError) as exc:
        validate_evidence({"ctrl": "bad\x00value"})
    assert exc.value.code == INVALID_EVIDENCE
    assert exc.value.exit_code == 2


def test_append_failure_leaves_log_unchanged(tmp_path):
    """When the append cannot complete, the log is byte-unchanged and LOG_APPEND_ERROR raised."""
    from lifecycle_errors import LOG_APPEND_ERROR, LifecycleError
    from lifecycle_log import append_transition

    # Point the log at a path whose parent is a regular file → open(O_CREAT) fails.
    not_a_dir = tmp_path / "afile"
    not_a_dir.write_text("x", encoding="utf-8")
    log = not_a_dir / "orders.jsonl"  # parent is a file, not a dir

    with pytest.raises(LifecycleError) as exc:
        append_transition(tmp_path, log, entity="t:orders", from_="A", to="B")
    assert exc.value.code == LOG_APPEND_ERROR
    assert exc.value.exit_code == 2


def test_append_evidence_is_validated_before_write(tmp_path):
    """append_transition rejects oversized evidence and writes nothing."""
    from lifecycle_errors import EVIDENCE_TOO_LARGE, LifecycleError
    from lifecycle_log import append_transition

    log = tmp_path / "orders.jsonl"
    with pytest.raises(LifecycleError) as exc:
        append_transition(
            tmp_path, log, entity="t:orders", from_="A", to="B",
            evidence={"blob": "x" * 5000},
        )
    assert exc.value.code == EVIDENCE_TOO_LARGE
    assert not log.exists()


def test_path_escape_rejected_before_read(tmp_path):
    from lifecycle_errors import PATH_ESCAPE
    from lifecycle_log import iter_events
    from path_safety import PathEscape

    with pytest.raises(PathEscape) as exc:
        iter_events(tmp_path, "../outside.jsonl", "t:orders")
    assert exc.value.code == PATH_ESCAPE
