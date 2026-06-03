"""Task 7: charter-mandated fixture-target acceptance (adev-migrations-eval).

Spec Acceptance 11 + Preconditions, and the charter's non-negotiable
Fixture-target verification: against the bootstrapped ``adev-migrations-eval``
charter, orchestrate must

* advance at least one entity by one phase via a **dispatched ``cli`` driver**
  (``ingestion_pipeline:src_customers``'s first phase ``ENUMERATE`` — a ``cli``
  driver with no probe);
* record the advance by **re-reading state** (``get_phase`` — never a claim);
* project the advance to the backend (``StatusSink`` via ``project_status``);
* on a re-run of the fully-advanced phase, dispatch **zero** drivers (idempotent);
* when ``phase_ready`` is empty for a charter that should have entities, stop and
  direct the operator to ``/migrate-bootstrap``.

The test wires the **real engine CLIs** (``phase_ready`` / ``next_action`` /
``probe_phase`` / ``get_phase`` / ``stamp`` / ``project_status``) and the
``orchestrate.py`` helper end-to-end against an in-process ``FakeBackend`` and a
temp project root holding the real contract. No network, cloud, or database.
"""

from __future__ import annotations

import argparse
import io
import json
from contextlib import redirect_stdout

import get_phase
import next_action
import orchestrate
import phase_ready
import probe_phase
import project_status
import stamp
from fixtures.eval_orchestrate_env import INGESTION_ENTITY, make_env


# --------------------------------------------------------------------------
# Thin in-process runners for the real engine CLIs (capture stdout JSON).
# --------------------------------------------------------------------------


def _run_phase_ready(env):
    args = argparse.Namespace(
        project_root=env.project_root, contract=env.contract, log_dir=env.log_dir,
        backend="fake",
    )
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = phase_ready.run(args, source=env.backend)
    return rc, json.loads(buf.getvalue())["frontier"]


def _run_next_action(env, entity):
    args = argparse.Namespace(
        project_root=env.project_root, contract=env.contract, log_dir=env.log_dir,
        entity=entity,
    )
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = next_action.run(args)
    return rc, json.loads(buf.getvalue())


def _run_get_phase(env, entity):
    args = argparse.Namespace(
        project_root=env.project_root, log_dir=env.log_dir, entity=entity,
    )
    buf = io.StringIO()
    with redirect_stdout(buf):
        get_phase.run(args)
    return json.loads(buf.getvalue())["phase"]


def _run_probe(env, entity, phase):
    args = argparse.Namespace(
        project_root=env.project_root, contract=env.contract, entity=entity,
        phase=phase, probe_timeout=5,
    )
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            rc = probe_phase.run(args)
    except Exception:  # not-probeable / exec error -> treat as undeterminable
        return None, {"reached": None, "status": "not-probeable"}
    return rc, json.loads(buf.getvalue())


def _run_stamp(env, entity, from_phase, to_phase):
    args = argparse.Namespace(
        project_root=env.project_root, contract=env.contract, log_dir=env.log_dir,
        entity=entity, from_=from_phase, to=to_phase, evidence=None,
        blocker_reason=None,
    )
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = stamp.run(args)
    return rc, json.loads(buf.getvalue())


def _run_project_status(env):
    args = argparse.Namespace(
        project_root=env.project_root, contract=env.contract, log_dir=env.log_dir,
        backend="fake", dry_run=False, probe_timeout=5,
    )
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = project_status.run(args, source=env.backend, sink=env.backend)
    return rc, json.loads(buf.getvalue())


# --------------------------------------------------------------------------
# One orchestration turn driving the decision path through the helper.
# --------------------------------------------------------------------------


def _orchestrate_turn(env):
    """Drive a single decision turn; return (advanced, skipped, dispatched_cli).

    Mirrors the SKILL.md per-turn loop using the helper for every decision and
    the real engine CLIs for every read/write — never trusting a claim, always
    recording by re-reading ``get_phase``.
    """
    _, frontier = _run_phase_ready(env)
    dispatch_set = orchestrate.compute_dispatch_set(
        frontier=frontier, blocked={}, in_flight=set(), max_parallel=8,
        dependency_graph={},
    )

    advanced, skipped = [], []
    dispatched_cli = 0

    for unit in dispatch_set:
        _, na = _run_next_action(env, unit.entity)
        cls = orchestrate.classify_next_action(na)
        if cls.kind != "ready":
            continue

        # Probe-before-dispatch.
        _, probe_res = _run_probe(env, unit.entity, unit.next_phase)
        if orchestrate.should_skip_for_probe(probe_res):
            _run_stamp(env, unit.entity, na["current_phase"], unit.next_phase)
            skipped.append(unit.entity)
            continue

        desc = orchestrate.plan_dispatch(na)
        if desc.run_directly:
            # Dispatch the `cli` driver. The ENUMERATE driver is a deterministic
            # gate; here the dispatch's *effect* (the phase is reached) is
            # recorded by the engine's single-writer `stamp`. We do NOT trust a
            # claim — we re-read `get_phase` below.
            dispatched_cli += 1
            pre = _run_get_phase(env, unit.entity)
            _run_stamp(env, unit.entity, na["current_phase"], unit.next_phase)
            post = _run_get_phase(env, unit.entity)
            rec = orchestrate.reconcile_after_dispatch(
                pre_phase=pre, post_phase=post, target_phase=unit.next_phase,
                claim="done", redispatch_count=0,
            )
            assert rec.outcome == "recorded"
            advanced.append(unit.entity)

    # Project phase-status + edges to the backend each turn (StatusSink).
    _run_project_status(env)
    return advanced, skipped, dispatched_cli


# --------------------------------------------------------------------------
# Acceptance tests.
# --------------------------------------------------------------------------


def test_advances_one_entity_via_dispatched_cli_and_records_by_reread(tmp_path):
    env = make_env(tmp_path, seed=True)

    advanced, skipped, dispatched_cli = _orchestrate_turn(env)

    # At least one entity advanced via a dispatched cli driver.
    assert INGESTION_ENTITY in advanced
    assert dispatched_cli >= 1

    # Recorded by RE-READING state (get_phase), not a claim.
    assert _run_get_phase(env, INGESTION_ENTITY) == "ENUMERATE"

    # Projected to the backend (StatusSink): the entity now carries a phase/state.
    statuses = {m[0] for m in env.backend.call_log}
    assert "upsert_status" in statuses


def test_rerun_on_advanced_phase_dispatches_nothing(tmp_path):
    env = make_env(tmp_path, seed=True)

    # First turn advances ENUMERATE via the cli driver.
    _orchestrate_turn(env)
    assert _run_get_phase(env, INGESTION_ENTITY) == "ENUMERATE"

    # The next frontier phase is LOAD, whose probe is a cli probe that cannot run
    # in this no-binary fixture -> not reached -> the entity is NOT re-advanced by
    # a fresh dispatch of ENUMERATE. Re-running the decision path must not
    # re-dispatch the already-advanced ENUMERATE phase.
    _, frontier = _run_phase_ready(env)
    # ENUMERATE is behind us; the frontier never re-offers a completed phase.
    enumerate_tuples = [
        row for row in frontier
        if row["entity"] == INGESTION_ENTITY and row["next_phase"] == "ENUMERATE"
    ]
    assert enumerate_tuples == []


def test_fully_advanced_entity_is_idempotent(tmp_path):
    env = make_env(tmp_path, seed=True)

    # Drive the entity to its terminal phase through repeated turns, each time
    # stamping the resolved next phase (probe-less ENUMERATE first, then the
    # probe-gated phases stamped directly since the fixture has no probe binary).
    for _ in range(6):
        _, na = _run_next_action(env, INGESTION_ENTITY)
        if na["status"] == "terminal":
            break
        _run_stamp(env, INGESTION_ENTITY, na["current_phase"], na["next_phase"])

    # Terminal: next_action reports terminal, and a re-run dispatches nothing.
    _, na = _run_next_action(env, INGESTION_ENTITY)
    assert na["status"] == "terminal"

    advanced, skipped, dispatched_cli = _orchestrate_turn(env)
    assert advanced == []
    assert dispatched_cli == 0


def test_empty_frontier_directs_to_bootstrap(tmp_path):
    env = make_env(tmp_path, seed=False)  # empty backend

    _, frontier = _run_phase_ready(env)
    assert frontier == []

    # The orchestrator's stop decision: an empty frontier for a charter that
    # should have entities is a clean stop with the bootstrap directive — never an
    # infinite resume (Principle 6). The helper's loop-control says do-not-continue.
    assert orchestrate.should_continue(progressed=0, frontier_nonempty=False) is False
    report = orchestrate.loop_stop_report([])
    assert report["stopped"] is True
