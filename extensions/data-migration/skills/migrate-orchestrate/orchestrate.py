"""Deterministic decision helper for the ``migrate-orchestrate`` skill.

The SKILL.md is delegation-only (constitution Principle 1): for each
``(entity, phase)`` it dispatches the engine-resolved per-phase driver and never
does the phase's work itself. This module carries the *testable* decision logic
the skill's per-turn loop relies on so the behavioral contract is unit-testable
independent of the markdown:

  * frontier → dispatch-set computation (this task);
  * probe-before-dispatch skip + record-by-re-read reconciliation, including the
    ``STAMP_MISSING`` re-dispatch-once-then-block guard (Task 2);
  * driver-kind routing + prompt sanitization + dispatch-path validation
    (Task 3);
  * resumable ``pipeline`` macro sub-step resolution (Task 4);
  * backend-projection descriptor, parallel cap, loop-stop, dry-run/until and
    the structured JSON summary (Task 5).

Every function here is *pure* over already-fetched engine CLI outputs (the prose
calls ``phase_ready`` / ``phase_blocked`` / ``next_action`` / ``probe_phase`` /
``get_phase`` / ``project_status`` and passes their parsed JSON in). The helper
performs **no I/O and dispatches nothing** — it only decides. That keeps the
orchestrator's truth on disk + backend (Principle 2) and the engine generic
(Principle 3): the prose runs the CLIs and the subagents, the helper shapes the
decisions.

Stdlib-only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Mapping, Optional, Sequence, Set, Tuple

# Named hard-stop / outcome sentinels (constitution Principle 6: fail visibly
# with one named code; the string value equals the identifier so the rendered
# form is stable and greppable, matching the engine ``lifecycle_errors``
# convention).
DRIVER_NOT_FOUND = "DRIVER_NOT_FOUND"
STAMP_MISSING = "STAMP_MISSING"
PATH_ESCAPE = "PATH_ESCAPE"

# IMPLEMENTATION RECONCILIATION (engine is the source of truth): the spec error
# table lists the unresolved-driver hard-stop as exit 2, but the already-built,
# validated engine ``next_action.py`` uses ``EXIT_UNRESOLVED = 3`` as its
# authoritative unresolved-driver hard-stop code. The orchestrate helper aligns
# to the engine's exit 3 (the engine is NOT changed).
EXIT_UNRESOLVED = 3

__all__ = [
    "DispatchUnit",
    "compute_dispatch_set",
    "DRIVER_NOT_FOUND",
    "STAMP_MISSING",
    "PATH_ESCAPE",
    "EXIT_UNRESOLVED",
    "should_skip_for_probe",
    "ReconcileResult",
    "reconcile_after_dispatch",
    "NextActionClass",
    "classify_next_action",
]


@dataclass(frozen=True)
class DispatchUnit:
    """A single dispatchable ``(entity, next_phase)`` the orchestrator advances.

    Derived purely from a fresh ``phase_ready`` frontier row. ``entity`` is the
    ``<entity_type>:<slug>`` id and ``next_phase`` the contract successor phase
    the engine resolved. The driver and ``driver_kind`` are resolved later (per
    unit, via ``next_action``) so this stays a thin frontier projection.
    """

    entity: str
    next_phase: str


def _blocked_entities(blocked: Mapping[str, Any]) -> Set[str]:
    """Collect the entity ids in any ``phase_blocked`` reason set.

    Accepts the ``phase_blocked`` CLI shape (``dangling_upstreams`` /
    ``no_driver`` / ``upstream_not_ready`` lists of ``{entity, ...}``). An entity
    in any reason set is not dispatchable this turn (Principle 6: it is recorded
    as blocked, never silently dropped — the prose surfaces it in the report).
    """
    out: Set[str] = set()
    for key in ("dangling_upstreams", "no_driver", "upstream_not_ready"):
        for row in blocked.get(key, []) or []:
            if isinstance(row, Mapping) and "entity" in row:
                out.add(row["entity"])
    return out


def compute_dispatch_set(
    frontier: Sequence[Mapping[str, str]],
    blocked: Mapping[str, Any],
    in_flight: Set[Tuple[str, str]],
    max_parallel: int,
    dependency_graph: Mapping[str, Sequence[str]],
    *,
    satisfied: Optional[Set[str]] = None,
) -> List[DispatchUnit]:
    """Return the dispatchable units for a *fresh* ``phase_ready`` frontier.

    The ``frontier`` argument is the single source of truth — the helper holds no
    cached prior frontier, so a re-run with a re-read frontier is the only input
    that matters (Principle 2, "disk + backend are the only truth, read every
    turn"). A unit is dispatchable iff:

    * it is on the fresh frontier (``[{entity, next_phase}, ...]``);
    * its entity is not in any ``blocked`` reason set;
    * it is not already ``in_flight`` this turn;
    * every graph-upstream of its entity is in ``satisfied`` (so a downstream
      entity does not dispatch ahead of an upstream that is itself advancing this
      turn — the dependency-graph gate).

    The returned set is then capped at ``max_parallel`` against the stable-sorted
    frontier order, with ``in_flight`` units counting against the cap (they
    already occupy a slot). An empty frontier yields ``[]``.
    """
    blocked_ids = _blocked_entities(blocked)
    satisfied = satisfied if satisfied is not None else set()

    # Stable, deterministic order so the parallel cap keeps a reproducible head.
    rows = sorted(frontier, key=lambda r: (r["entity"], r["next_phase"]))

    # in_flight units already consume parallelism slots.
    free_slots = max(0, max_parallel - len(in_flight))

    out: List[DispatchUnit] = []
    for row in rows:
        entity = row["entity"]
        next_phase = row["next_phase"]
        key = (entity, next_phase)

        if entity in blocked_ids:
            continue
        if key in in_flight:
            continue
        upstreams = dependency_graph.get(entity, []) or []
        if any(up not in satisfied for up in upstreams):
            continue

        if len(out) >= free_slots:
            break
        out.append(DispatchUnit(entity=entity, next_phase=next_phase))

    return out


# --------------------------------------------------------------------------
# Task 2: probe-before-dispatch + record-by-re-read + next_action classification
# --------------------------------------------------------------------------

# The phase-unknown sentinel mirrors the engine (an entity with no events is at
# P_UNKNOWN). Used to distinguish "did not advance" from a real phase label.
P_UNKNOWN = "P_UNKNOWN"


def should_skip_for_probe(probe_result: Optional[Mapping[str, Any]]) -> bool:
    """Return True when a ready phase's source-of-truth probe already holds.

    Probe-before-dispatch (Principle 2): when the phase's ``probe_phase`` result
    shows the phase already *reached*, the orchestrator stamps it and skips the
    dispatch — running the driver again would be needless work. A ``not-reached``
    or ``not-probeable`` (``reached: None``) result, or a missing result, never
    skips: the dispatch proceeds. ``reached`` is trusted only when it is exactly
    ``True`` (a ``None`` is undeterminable, never conflated with reached).
    """
    if not isinstance(probe_result, Mapping):
        return False
    return probe_result.get("reached") is True


@dataclass(frozen=True)
class ReconcileResult:
    """The outcome of re-reading state after a dispatch.

    * ``outcome`` — ``recorded`` (the advance is confirmed by a re-read),
      ``stamp_missing`` (the subagent claimed ``done`` but state did not advance —
      re-dispatch once), or ``blocked`` (a second failed reconcile — give up and
      record the block; Principle 6).
    * ``redispatch`` — True only for the first ``stamp_missing`` (re-dispatch the
      same unit exactly once); False otherwise.
    * ``error`` — ``STAMP_MISSING`` when the outcome is ``stamp_missing`` or
      ``blocked`` (the named, greppable code), else ``None``.
    """

    outcome: str
    redispatch: bool
    error: Optional[str]


def reconcile_after_dispatch(
    pre_phase: str,
    post_phase: str,
    target_phase: str,
    claim: str,
    redispatch_count: int,
    *,
    probe_result: Optional[Mapping[str, Any]] = None,
) -> ReconcileResult:
    """Reconcile a dispatch result by **re-reading** state — never the claim.

    The orchestrator does not trust the subagent's ``done`` claim (Principle 2):
    it re-reads ``get_phase`` (``pre_phase`` → ``post_phase``) and, when the
    phase carries a probe, re-runs ``probe_phase`` (``probe_result``). The advance
    is confirmed when EITHER the re-read phase label reached ``target_phase``
    (and moved off ``pre_phase``) OR the supplied probe holds.

    When the advance is unconfirmed despite a ``done`` claim, the result is a
    ``STAMP_MISSING``: the first occurrence (``redispatch_count == 0``) returns
    ``stamp_missing`` with ``redispatch=True`` (re-dispatch the unit once); a
    later occurrence (``redispatch_count >= 1``) returns ``blocked`` — the entity
    is marked blocked rather than retried forever (no infinite loop).
    """
    probe_holds = should_skip_for_probe(probe_result)
    advanced = probe_holds or (
        post_phase == target_phase and post_phase != pre_phase
    )

    if advanced:
        return ReconcileResult(outcome="recorded", redispatch=False, error=None)

    # State did not advance. If the subagent claimed done, this is a STAMP_MISSING.
    if redispatch_count >= 1:
        return ReconcileResult(
            outcome="blocked", redispatch=False, error=STAMP_MISSING
        )
    return ReconcileResult(
        outcome="stamp_missing", redispatch=True, error=STAMP_MISSING
    )


@dataclass(frozen=True)
class NextActionClass:
    """The classified ``next_action`` tagged-union result.

    Mirrors the engine ``next_action`` output (``ready`` / ``terminal`` /
    ``unresolved``). ``unresolved`` carries the ``DRIVER_NOT_FOUND`` hard-stop and
    the engine's ``EXIT_UNRESOLVED`` (3); ``driver`` is ``None`` for every
    non-ready kind — the helper **never fabricates a fallback driver**
    (Principle 1).
    """

    kind: str
    driver: Optional[str]
    driver_kind: Optional[str]
    next_phase: Optional[str]
    command: Optional[Sequence[str]]
    macro_next: Optional[str]
    error: Optional[str]
    exit_code: int


def classify_next_action(result: Mapping[str, Any]) -> NextActionClass:
    """Classify an engine ``next_action`` JSON result into a decision record.

    * ``status: ready`` → ``kind=ready`` with the resolved ``driver`` /
      ``driver_kind`` / ``command`` (and ``macro_next`` for a ``pipeline`` kind).
    * ``status: terminal`` → ``kind=terminal`` (no successor; nothing to dispatch).
    * ``status: unresolved`` → ``kind=unresolved`` with ``error=DRIVER_NOT_FOUND``
      and ``exit_code=EXIT_UNRESOLVED`` (3) — the delegation-only hard-stop. The
      helper records the absence of a binding; it never invents one.
    """
    status = result.get("status")
    if status == "ready":
        return NextActionClass(
            kind="ready",
            driver=result.get("driver"),
            driver_kind=result.get("driver_kind"),
            next_phase=result.get("next_phase"),
            command=result.get("command"),
            macro_next=result.get("macro_next"),
            error=None,
            exit_code=0,
        )
    if status == "terminal":
        return NextActionClass(
            kind="terminal",
            driver=None,
            driver_kind=None,
            next_phase=result.get("next_phase"),
            command=None,
            macro_next=None,
            error=None,
            exit_code=0,
        )
    # unresolved (or any unrecognized status): delegation-only hard-stop. Never a
    # fabricated fallback driver.
    return NextActionClass(
        kind="unresolved",
        driver=None,
        driver_kind=None,
        next_phase=result.get("next_phase"),
        command=None,
        macro_next=None,
        error=DRIVER_NOT_FOUND,
        exit_code=EXIT_UNRESOLVED,
    )
