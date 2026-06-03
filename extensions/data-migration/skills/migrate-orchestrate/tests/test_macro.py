"""Task 4: resumable pipeline macro sub-step expansion.

Covers spec Acceptance 4 and the macro Behaviors / error (pipeline sub-step
fails). The fixed adev chain is the engine's ``MACRO_CHAIN``
(``specify → review-specs → plan → route → implement → validate``). The helper
consumes the engine's ``macro_next`` decision (it does NOT re-derive the chain),
and decides what the orchestrator does with it:

* ``next_macro_substep(recorded, available)`` returns the single next adev step
  (one sub-step per turn), skipping ``route`` when it is absent from the
  available steps for the entity.
* Resumability: a partial ``recorded`` set resumes at the first un-recorded step
  and never re-emits a completed step.
* ``macro_decision(...)`` returns ``stamp_phase`` when ``macro_next is None`` AND
  the phase probe holds; ``dispatch_substep`` when a step is pending;
  ``blocked_at(step)`` when the just-run sub-step failed.
"""

from __future__ import annotations

import orchestrate

# Mirror of the engine's fixed chain — used only to drive the test inputs (the
# helper itself does not hardcode it; it consumes ``macro_next`` / the available
# step list passed in).
CHAIN = ["specify", "review-specs", "plan", "route", "implement", "validate"]


def test_next_substep_is_first_unrecorded():
    assert orchestrate.next_macro_substep(recorded=[], available=CHAIN) == "specify"
    assert (
        orchestrate.next_macro_substep(recorded=["specify"], available=CHAIN)
        == "review-specs"
    )


def test_one_substep_per_turn_resumes_partial():
    recorded = ["specify", "review-specs", "plan"]
    # route present -> next is route.
    assert orchestrate.next_macro_substep(recorded=recorded, available=CHAIN) == "route"


def test_route_skipped_when_absent():
    # route is not in the available steps for this entity -> skip to implement.
    available = ["specify", "review-specs", "plan", "implement", "validate"]
    recorded = ["specify", "review-specs", "plan"]
    assert (
        orchestrate.next_macro_substep(recorded=recorded, available=available)
        == "implement"
    )


def test_never_reemits_a_completed_step():
    recorded = ["specify", "review-specs", "plan", "route", "implement"]
    nxt = orchestrate.next_macro_substep(recorded=recorded, available=CHAIN)
    assert nxt == "validate"
    assert nxt not in recorded


def test_all_recorded_yields_none():
    assert orchestrate.next_macro_substep(recorded=CHAIN, available=CHAIN) is None


# --------------------------------------------------------------------------
# macro_decision — stamp_phase / dispatch_substep / blocked_at
# --------------------------------------------------------------------------


def test_decision_dispatch_substep_when_pending():
    out = orchestrate.macro_decision(
        macro_next="plan",
        probe_result=None,
        last_substep_failed=False,
    )
    assert out.action == "dispatch_substep"
    assert out.substep == "plan"


def test_decision_stamp_phase_when_macro_next_null_and_probe_holds():
    out = orchestrate.macro_decision(
        macro_next=None,
        probe_result={"reached": True, "status": "reached"},
        last_substep_failed=False,
    )
    assert out.action == "stamp_phase"


def test_decision_not_stamped_when_macro_next_null_but_probe_absent():
    # Every sub-step recorded but the phase probe does NOT hold -> not stamped;
    # the phase is not yet reached (no false advance).
    out = orchestrate.macro_decision(
        macro_next=None,
        probe_result={"reached": False, "status": "not-reached"},
        last_substep_failed=False,
    )
    assert out.action != "stamp_phase"
    assert out.action == "await_probe"


def test_decision_blocked_at_failed_substep():
    out = orchestrate.macro_decision(
        macro_next="implement",
        probe_result=None,
        last_substep_failed=True,
    )
    assert out.action == "blocked_at"
    assert out.substep == "implement"
    # Resumable: re-entered at macro_next (the failed step), not restarted.
    assert out.resume_at == "implement"
