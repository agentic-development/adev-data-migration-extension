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
