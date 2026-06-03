"""Task 5: backend projection, parallel cap, loop-control, dry-run, until, summary.

Covers spec Acceptance 8, 9, 10 and Principle 6 (fail visibly — blocked report,
no infinite loop).

* ``should_continue(progressed, frontier_nonempty)`` — re-invoke ``--resume`` only
  while progress is made AND the frontier is non-empty.
* ``loop_stop_report(remaining_blocked)`` — the blocked report emitted when zero
  entities advanced and all remaining are blocked (no infinite resume).
* ``cap_parallel(dispatch_set, max_parallel)`` — honour ``--max-parallel``
  (default ``min(8, cores-2)``).
* ``resolve_max_parallel(requested)`` — the default resolution.
* ``dry_run_plan(frontier, resolved_drivers)`` — frontier + driver each tuple
  would dispatch, ``dispatched: 0``.
* ``apply_until(dispatch_set, until_phase, ...)`` — stop each entity at the target
  phase.
* ``summary(...)`` — the structured JSON summary shape.
"""

from __future__ import annotations

import orchestrate


# --------------------------------------------------------------------------
# should_continue / loop_stop_report
# --------------------------------------------------------------------------


def test_should_continue_only_when_progress_and_frontier_nonempty():
    assert orchestrate.should_continue(progressed=2, frontier_nonempty=True) is True
    assert orchestrate.should_continue(progressed=0, frontier_nonempty=True) is False
    assert orchestrate.should_continue(progressed=3, frontier_nonempty=False) is False
    assert orchestrate.should_continue(progressed=0, frontier_nonempty=False) is False


def test_loop_stop_report_lists_remaining_blocked():
    remaining = [
        {"entity": "transformation_pipeline:order_summary", "reason": "no_driver"},
        {"entity": "ingestion_pipeline:stg_a", "reason": "upstream_not_ready"},
    ]
    report = orchestrate.loop_stop_report(remaining)
    assert report["stopped"] is True
    assert report["blocked_count"] == 2
    # Every blocked entity is surfaced — never silently dropped (Principle 6).
    entities = {b["entity"] for b in report["blocked"]}
    assert "transformation_pipeline:order_summary" in entities
    assert "ingestion_pipeline:stg_a" in entities


def test_loop_stop_report_empty_is_clean_stop():
    report = orchestrate.loop_stop_report([])
    assert report["stopped"] is True
    assert report["blocked_count"] == 0


# --------------------------------------------------------------------------
# cap_parallel / resolve_max_parallel
# --------------------------------------------------------------------------


def test_cap_parallel_truncates_to_max():
    units = [orchestrate.DispatchUnit(f"t:e{i}", "P") for i in range(5)]
    capped = orchestrate.cap_parallel(units, 2)
    assert len(capped) == 2
    assert capped == units[:2]


def test_cap_parallel_noop_when_under_cap():
    units = [orchestrate.DispatchUnit("t:e0", "P")]
    assert orchestrate.cap_parallel(units, 8) == units


def test_resolve_max_parallel_explicit_request_wins():
    assert orchestrate.resolve_max_parallel(3) == 3


def test_resolve_max_parallel_default_is_min_8_cores_minus_2():
    # Default: min(8, cores-2), floored at 1.
    got = orchestrate.resolve_max_parallel(None, cores=16)
    assert got == 8
    assert orchestrate.resolve_max_parallel(None, cores=4) == 2
    assert orchestrate.resolve_max_parallel(None, cores=1) == 1


# --------------------------------------------------------------------------
# dry_run_plan
# --------------------------------------------------------------------------


def test_dry_run_plan_prints_frontier_and_resolved_drivers_dispatches_zero():
    frontier = [
        {"entity": "ingestion_pipeline:stg_a", "next_phase": "ENUMERATE"},
    ]
    resolved = {
        ("ingestion_pipeline:stg_a", "ENUMERATE"): {
            "driver": "enumerate_sources",
            "driver_kind": "cli",
        },
    }
    plan = orchestrate.dry_run_plan(frontier, resolved)
    assert plan["dispatched"] == 0
    assert plan["dry_run"] is True
    row = plan["plan"][0]
    assert row["entity"] == "ingestion_pipeline:stg_a"
    assert row["next_phase"] == "ENUMERATE"
    assert row["driver"] == "enumerate_sources"
    assert row["driver_kind"] == "cli"


# --------------------------------------------------------------------------
# apply_until
# --------------------------------------------------------------------------


def test_apply_until_stops_each_entity_at_target_phase():
    units = [
        orchestrate.DispatchUnit("ingestion_pipeline:stg_a", "VERIFY"),
        orchestrate.DispatchUnit("ingestion_pipeline:stg_b", "LOAD"),
    ]
    phase_order = ["ENUMERATE", "LOAD", "VERIFY"]
    # until LOAD: stg_a's next is VERIFY (past LOAD) -> dropped; stg_b's next is
    # LOAD (== target) -> kept.
    kept = orchestrate.apply_until(units, until_phase="LOAD", phase_order=phase_order)
    assert [u.entity for u in kept] == ["ingestion_pipeline:stg_b"]


def test_apply_until_none_keeps_all():
    units = [orchestrate.DispatchUnit("t:e0", "VERIFY")]
    assert orchestrate.apply_until(units, until_phase=None, phase_order=["VERIFY"]) == units


# --------------------------------------------------------------------------
# summary
# --------------------------------------------------------------------------


def test_summary_shape():
    out = orchestrate.summary(
        advanced=["ingestion_pipeline:stg_a"],
        skipped=["ingestion_pipeline:stg_b"],
        blocked=[{"entity": "transformation_pipeline:order_summary", "reason": "no_driver"}],
        dispatched=1,
        dry_run=False,
    )
    assert out["advanced"] == ["ingestion_pipeline:stg_a"]
    assert out["skipped"] == ["ingestion_pipeline:stg_b"]
    assert out["blocked"][0]["entity"] == "transformation_pipeline:order_summary"
    assert out["dispatched"] == 1
    assert out["dry_run"] is False
    # Counts for at-a-glance reporting.
    assert out["counts"]["advanced"] == 1
    assert out["counts"]["blocked"] == 1


def test_summary_dry_run_marks_zero_dispatched():
    out = orchestrate.summary(
        advanced=[], skipped=[], blocked=[], dispatched=0, dry_run=True
    )
    assert out["dry_run"] is True
    assert out["dispatched"] == 0


# --------------------------------------------------------------------------
# project_status_descriptor — backend projection descriptor (Principle 3)
# --------------------------------------------------------------------------


def test_project_status_descriptor_is_a_call_spec_not_a_write():
    # The helper shapes WHAT to project; the prose runs project_status. The
    # descriptor names the CLI + backend selector and never writes itself.
    desc = orchestrate.project_status_descriptor(backend="fake")
    assert desc["cli"] == "project_status"
    assert desc["backend"] == "fake"
    assert desc["writes_directly"] is False
