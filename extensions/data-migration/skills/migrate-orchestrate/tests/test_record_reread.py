"""Task 2: probe-before-dispatch + record-by-re-read + next_action classification.

Covers spec Acceptance 5-6 and the error table (STAMP_MISSING, DRIVER_NOT_FOUND):

* ``should_skip_for_probe`` — True when the phase probe already holds (the
  orchestrator stamps + skips the dispatch; Principle 2 "probe before dispatch").
* ``reconcile_after_dispatch`` — re-reads ``get_phase`` / ``probe_phase`` to
  confirm an advance, never trusting the subagent's ``done`` claim. A claimed
  ``done`` that did not advance state yields ``stamp_missing``; a second failed
  reconcile yields ``blocked`` (re-dispatch-once-then-block guard).
* ``classify_next_action`` — maps the engine ``next_action`` tagged union;
  ``status: unresolved`` becomes the ``DRIVER_NOT_FOUND`` hard-stop sentinel
  (never a fabricated fallback driver; Principle 1).
"""

from __future__ import annotations

import orchestrate


# --------------------------------------------------------------------------
# should_skip_for_probe
# --------------------------------------------------------------------------


def test_skip_when_probe_reached():
    # probe_phase shape: {"reached": true, "status": "reached"} / exit 0.
    assert orchestrate.should_skip_for_probe({"reached": True, "status": "reached"}) is True


def test_no_skip_when_probe_not_reached():
    assert orchestrate.should_skip_for_probe({"reached": False, "status": "not-reached"}) is False


def test_no_skip_when_not_probeable():
    # probe.kind none / absent -> undeterminable -> must NOT skip (dispatch).
    assert orchestrate.should_skip_for_probe({"reached": None, "status": "not-probeable"}) is False


def test_no_skip_when_probe_result_missing():
    assert orchestrate.should_skip_for_probe(None) is False


# --------------------------------------------------------------------------
# reconcile_after_dispatch
# --------------------------------------------------------------------------


def test_reconcile_records_when_phase_advanced():
    # State advanced from the pre-phase to the target phase -> recorded.
    out = orchestrate.reconcile_after_dispatch(
        pre_phase="P_UNKNOWN",
        post_phase="ENUMERATE",
        target_phase="ENUMERATE",
        claim="done",
        redispatch_count=0,
    )
    assert out.outcome == "recorded"


def test_reconcile_stamp_missing_when_claimed_but_not_advanced():
    # Subagent claims done but the re-read shows no advance -> stamp_missing
    # (signals re-dispatch once).
    out = orchestrate.reconcile_after_dispatch(
        pre_phase="P_UNKNOWN",
        post_phase="P_UNKNOWN",
        target_phase="ENUMERATE",
        claim="done",
        redispatch_count=0,
    )
    assert out.outcome == "stamp_missing"
    assert out.redispatch is True


def test_reconcile_blocks_after_second_failed_reconcile():
    # Second failed reconcile (redispatch already happened once) -> blocked.
    out = orchestrate.reconcile_after_dispatch(
        pre_phase="P_UNKNOWN",
        post_phase="P_UNKNOWN",
        target_phase="ENUMERATE",
        claim="done",
        redispatch_count=1,
    )
    assert out.outcome == "blocked"
    assert out.redispatch is False


def test_reconcile_probe_confirms_advance_even_if_phase_label_equal():
    # When a probe is supplied and holds, the advance is confirmed by the probe
    # (record-by-re-read via probe_phase), not only by the phase label.
    out = orchestrate.reconcile_after_dispatch(
        pre_phase="LOAD",
        post_phase="LOAD",
        target_phase="LOAD",
        claim="done",
        redispatch_count=0,
        probe_result={"reached": True, "status": "reached"},
    )
    assert out.outcome == "recorded"


# --------------------------------------------------------------------------
# classify_next_action
# --------------------------------------------------------------------------


def test_classify_ready():
    result = {
        "status": "ready",
        "entity": "ingestion_pipeline:stg_a",
        "next_phase": "ENUMERATE",
        "driver": "enumerate_sources",
        "driver_kind": "cli",
        "command": ["migrate", "enumerate", "ingestion", "stg_a"],
    }
    out = orchestrate.classify_next_action(result)
    assert out.kind == "ready"
    assert out.driver_kind == "cli"
    assert out.error is None


def test_classify_terminal():
    result = {"status": "terminal", "entity": "x:y", "next_phase": None}
    out = orchestrate.classify_next_action(result)
    assert out.kind == "terminal"


def test_classify_unresolved_is_driver_not_found_hard_stop():
    result = {
        "status": "unresolved",
        "entity": "transformation_pipeline:order_summary",
        "next_phase": "MODEL",
    }
    out = orchestrate.classify_next_action(result)
    assert out.kind == "unresolved"
    assert out.error == orchestrate.DRIVER_NOT_FOUND
    # Engine reconciliation: the hard-stop exit code is the engine's EXIT 3, not
    # the spec error table's exit 2.
    assert out.exit_code == 3
    # Never a fabricated fallback driver (Principle 1).
    assert out.driver is None
