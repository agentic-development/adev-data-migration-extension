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

import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

# The engine's shared path-safety guard is reused verbatim for dispatch-path
# validation (single canonical source; the helper does not re-implement it). The
# import is resolved via the test conftest / the skill's runtime sys.path, which
# prepends the engine dir. It is optional at import time so the pure decision
# functions remain importable even where the engine dir is not on the path; the
# path-validation surface raises a clear error if it is genuinely unavailable.
try:  # pragma: no cover - import wiring
    from path_safety import PathEscape as _EnginePathEscape
    from path_safety import safe_resolve as _engine_safe_resolve
except Exception:  # pragma: no cover - import wiring
    _engine_safe_resolve = None
    _EnginePathEscape = None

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
    "PROMPT_STR_LIMIT",
    "DispatchError",
    "PathEscapeError",
    "DispatchDescriptor",
    "plan_dispatch",
    "sanitize_for_prompt",
    "sanitize_dispatch_fields",
    "validate_dispatch_path",
    "is_credential_reference_safe",
    "next_macro_substep",
    "MacroDecision",
    "macro_decision",
    "should_continue",
    "loop_stop_report",
    "cap_parallel",
    "resolve_max_parallel",
    "dry_run_plan",
    "apply_until",
    "summary",
    "project_status_descriptor",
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


# --------------------------------------------------------------------------
# Task 3: driver-kind dispatch routing + prompt sanitization + path safety
# --------------------------------------------------------------------------

# Bound interpolated entity-derived strings so a malicious/corrupt source entity
# name can never inject an unbounded payload into a dispatch prompt (Principle 4
# / SEC: prompt-injection guard).
PROMPT_STR_LIMIT = 512

# The recognized driver kinds. ``cli`` runs directly (a deterministic gate, not a
# delegation violation); ``skill`` / ``specialist`` dispatch a fresh subagent;
# ``pipeline`` macro-expands. An unrecognized kind is a hard error — never a
# silent generic fallback (Principle 1).
_DRIVER_KINDS = {"cli", "skill", "specialist", "pipeline"}


class DispatchError(Exception):
    """An unroutable driver kind (delegation-only: never a fabricated fallback)."""


class PathEscapeError(Exception):
    """A dispatch path that escapes the project root (carries ``PATH_ESCAPE``)."""

    code = PATH_ESCAPE


@dataclass(frozen=True)
class DispatchDescriptor:
    """A *descriptor* of how a unit would be dispatched — the helper decides, the
    prose acts.

    The helper never invokes a subagent or runs a CLI itself (delegation purity):
    it returns this descriptor and the SKILL.md prose performs the actual
    dispatch. ``mode`` is the ``driver_kind``; ``run_directly`` is set for ``cli``;
    ``subagent`` is set for ``skill`` / ``specialist`` (with ``invoke`` naming the
    skill or role); ``macro`` is set for ``pipeline`` (with ``macro_next`` the
    resume step).
    """

    mode: str
    entity: str
    next_phase: str
    driver: str
    run_directly: bool = False
    subagent: bool = False
    macro: bool = False
    invoke: Optional[str] = None
    command: Optional[Sequence[str]] = None
    macro_next: Optional[str] = None


def plan_dispatch(unit: Mapping[str, Any]) -> DispatchDescriptor:
    """Route a ready ``next_action`` result to a dispatch descriptor by kind.

    ``unit`` is the ready record (the ``classify_next_action`` output rendered as a
    mapping, or the raw engine result — both expose ``driver_kind`` / ``driver`` /
    ``command`` / ``macro_next``). Routing:

    * ``cli`` → ``run_directly`` descriptor carrying the argv (executed
      ``shell=False`` by the prose).
    * ``skill`` / ``specialist`` → ``subagent`` descriptor whose ``invoke`` names
      the skill to invoke or the role to adopt.
    * ``pipeline`` → ``macro`` descriptor carrying ``macro_next`` (the resume step).

    An unrecognized ``driver_kind`` raises :class:`DispatchError` — the
    orchestrator hard-stops rather than improvising a generic dispatch
    (Principle 1).
    """
    kind = unit.get("driver_kind")
    if kind not in _DRIVER_KINDS:
        raise DispatchError(f"unroutable driver_kind: {kind!r}")

    entity = unit.get("entity", "")
    next_phase = unit.get("next_phase", "")
    driver = unit.get("driver", "")

    if kind == "cli":
        return DispatchDescriptor(
            mode="cli",
            entity=entity,
            next_phase=next_phase,
            driver=driver,
            run_directly=True,
            command=unit.get("command"),
        )
    if kind in ("skill", "specialist"):
        return DispatchDescriptor(
            mode=kind,
            entity=entity,
            next_phase=next_phase,
            driver=driver,
            subagent=True,
            invoke=driver,
        )
    # pipeline
    return DispatchDescriptor(
        mode="pipeline",
        entity=entity,
        next_phase=next_phase,
        driver=driver,
        macro=True,
        macro_next=unit.get("macro_next"),
    )


# Characters that must never reach a dispatch prompt verbatim: control chars,
# backticks, and the brace pairs used by prompt templating ({{ }}). Newlines are
# control chars (handled by the ord < 0x20 filter).
_BACKTICK = "`"
_BRACE_RE = re.compile(r"[{}]")


def sanitize_for_prompt(value: object) -> str:
    """Return a bounded, printable, injection-neutral rendering of an entity string.

    Entity ids, phase names and driver paths are *source-derived* — a corrupt or
    malicious source could carry newlines, backticks or ``{{ }}`` templating to
    inject instructions into a dispatch prompt. This neutralizes them:

    * control characters (anything below 0x20 — including newlines/CR/ESC — and
      DEL) are stripped;
    * backticks and braces (``{`` / ``}``) are stripped so no code-span or
      template marker survives;
    * the result is bounded to :data:`PROMPT_STR_LIMIT`.

    No raw source-derived value is ever interpolated verbatim — the prose calls
    this before embedding any entity-derived value in a subagent prompt.
    """
    text = str(value)
    cleaned = "".join(
        ch for ch in text if ord(ch) >= 32 and ord(ch) != 127 and ch != _BACKTICK
    )
    cleaned = _BRACE_RE.sub("", cleaned)
    return cleaned.strip()[:PROMPT_STR_LIMIT]


def sanitize_dispatch_fields(
    entity: str, phase: str, driver_path: str
) -> Dict[str, str]:
    """Sanitize the three entity-derived dispatch fields together.

    Convenience over :func:`sanitize_for_prompt` for the common dispatch case:
    returns ``{"entity", "phase", "driver_path"}`` all neutralized, so the prose
    interpolates only sanitized values into a subagent prompt.
    """
    return {
        "entity": sanitize_for_prompt(entity),
        "phase": sanitize_for_prompt(phase),
        "driver_path": sanitize_for_prompt(driver_path),
    }


def validate_dispatch_path(project_root: os.PathLike | str, path: str):
    """Validate a dispatch path is a project-root descendant, or raise.

    Delegates to the engine's :func:`path_safety.safe_resolve` (single canonical
    source) — a path with a ``..`` component, an absolute escape, or a final
    symlink whose target escapes the root is rejected. The engine's
    ``PathEscape`` is re-raised as :class:`PathEscapeError` (carrying the
    ``PATH_ESCAPE`` code) so callers depend on this module's surface, not the
    engine's internals. Returns the resolved real path on success.
    """
    if _engine_safe_resolve is None:  # pragma: no cover - import wiring
        raise PathEscapeError(
            "path_safety unavailable: engine dir not on sys.path"
        )
    try:
        return _engine_safe_resolve(project_root, path)
    except _EnginePathEscape as exc:
        raise PathEscapeError(str(exc)) from exc


# A credential reference is an env-var NAME (optionally ``$``-prefixed): short,
# uppercase/underscore. A long opaque token-shaped string is a credential LITERAL
# and must never be embedded (Principle 4).
_ENV_VAR_NAME_RE = re.compile(r"^\$?[A-Z][A-Z0-9_]*$")
_MAX_ENV_VAR_NAME_LEN = 64


def is_credential_reference_safe(value: str) -> bool:
    """Return True when ``value`` is an env-var NAME reference, not a literal token.

    Dispatch prompts and evidence reference credentials by environment-variable
    **name** only (Principle 4). This guard accepts a bounded uppercase env-var
    name (optionally ``$``-prefixed) and rejects anything token-shaped (long,
    mixed-case, or carrying non-name characters) — so a literal secret is flagged
    before it can be embedded.
    """
    text = str(value)
    if len(text) > _MAX_ENV_VAR_NAME_LEN:
        return False
    return bool(_ENV_VAR_NAME_RE.match(text))


# --------------------------------------------------------------------------
# Task 4: resumable pipeline macro sub-step expansion
# --------------------------------------------------------------------------


def next_macro_substep(
    recorded: Sequence[str],
    available: Sequence[str],
) -> Optional[str]:
    """Return the single next adev macro step to dispatch this turn, or ``None``.

    A ``pipeline`` phase is driven one sub-step per turn along the fixed adev
    chain (``available`` — the engine's ``MACRO_CHAIN``, with ``route`` omitted
    for an entity that has no route step). ``recorded`` is the set of
    ``<phase>/<step>`` macro sub-events already present (re-read fresh each turn,
    never carried in memory — Principle 2). The first step in ``available`` with
    no recorded sub-event is returned; a fully-recorded macro yields ``None`` (the
    resume point that lets a re-run continue at the correct step and never re-run
    a completed adev step). The helper consumes the chain order from ``available``
    — it does not re-derive it (the engine's ``next_action`` owns the chain).
    """
    recorded_set = set(recorded)
    for step in available:
        if step not in recorded_set:
            return step
    return None


@dataclass(frozen=True)
class MacroDecision:
    """What the orchestrator does this turn for a ``pipeline`` phase.

    * ``dispatch_substep`` — a sub-step is pending; dispatch ``substep`` as a fresh
      subagent invoking that adev skill.
    * ``stamp_phase`` — every sub-step is recorded (``macro_next is None``) AND the
      phase probe holds; stamp the macro phase reached.
    * ``await_probe`` — every sub-step is recorded but the phase probe does not yet
      hold; do not stamp (no false advance).
    * ``blocked_at`` — the just-run sub-step failed; the phase is blocked at
      ``substep`` and resumable at ``resume_at`` (the same step).
    """

    action: str
    substep: Optional[str] = None
    resume_at: Optional[str] = None


def macro_decision(
    macro_next: Optional[str],
    probe_result: Optional[Mapping[str, Any]],
    last_substep_failed: bool,
) -> MacroDecision:
    """Decide the macro action for a ``pipeline`` phase this turn.

    Precedence:

    1. ``last_substep_failed`` → ``blocked_at(macro_next)`` (a BLOCK/FAIL in a
       gate sub-step like ``review-specs`` / ``validate`` marks the macro phase
       blocked at that step, resumable at ``macro_next``).
    2. ``macro_next`` is a step → ``dispatch_substep`` (one sub-step per turn).
    3. ``macro_next is None`` AND the phase probe holds → ``stamp_phase`` (every
       sub-step recorded and the phase is genuinely reached).
    4. ``macro_next is None`` but the probe does not hold → ``await_probe`` (do not
       stamp — record-by-re-read, never a false advance).
    """
    if last_substep_failed:
        return MacroDecision(
            action="blocked_at", substep=macro_next, resume_at=macro_next
        )
    if macro_next is not None:
        return MacroDecision(action="dispatch_substep", substep=macro_next)
    if should_skip_for_probe(probe_result):
        return MacroDecision(action="stamp_phase")
    return MacroDecision(action="await_probe")


# --------------------------------------------------------------------------
# Task 5: backend projection, parallel cap, loop-control, dry-run, until, summary
# --------------------------------------------------------------------------

# Default parallelism cap when ``--max-parallel`` is not given: leave headroom for
# the orchestrator + OS, bounded at 8 to keep subagent fan-out reasonable.
_DEFAULT_PARALLEL_CEILING = 8


def should_continue(progressed: int, frontier_nonempty: bool) -> bool:
    """Re-invoke ``--resume`` only while progress is made AND the frontier is non-empty.

    Loop control (Principle 6, no infinite resume): the orchestrator re-invokes
    itself only when at least one entity advanced this turn *and* the readiness
    frontier still has work. A turn that advances zero entities, or an empty
    frontier, terminates the loop — the caller then emits the blocked report.
    """
    return progressed > 0 and frontier_nonempty


def loop_stop_report(remaining_blocked: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Build the terminal blocked report (no infinite resume).

    Emitted when a full turn advances zero entities and all remaining entities are
    blocked. Every blocked entity is listed (counted) so the exclusion is visible,
    never silently dropped (Principle 6). A clean run with nothing blocked is still
    a valid stop (``blocked_count == 0``).
    """
    blocked = list(remaining_blocked)
    return {
        "stopped": True,
        "blocked_count": len(blocked),
        "blocked": blocked,
    }


def resolve_max_parallel(requested: Optional[int], *, cores: Optional[int] = None) -> int:
    """Resolve the effective parallelism cap.

    An explicit ``--max-parallel`` request wins (when a positive integer). Absent a
    request, the default is ``min(8, cores - 2)`` floored at 1 — leaving CPU
    headroom for the orchestrator while bounding subagent fan-out. ``cores`` is
    injectable for tests; in production the prose passes ``os.cpu_count()``.
    """
    if requested is not None and requested > 0:
        return requested
    if cores is None:
        cores = os.cpu_count() or 1
    return max(1, min(_DEFAULT_PARALLEL_CEILING, cores - 2))


def cap_parallel(
    dispatch_set: Sequence["DispatchUnit"], max_parallel: int
) -> List["DispatchUnit"]:
    """Truncate a dispatch set to ``max_parallel`` units (stable head).

    The dependency-graph gating already happened in :func:`compute_dispatch_set`;
    this is the final hard cap on concurrent dispatches this turn. Order is
    preserved so the cap is deterministic.
    """
    if max_parallel < 0:
        max_parallel = 0
    return list(dispatch_set[:max_parallel])


def dry_run_plan(
    frontier: Sequence[Mapping[str, str]],
    resolved_drivers: Mapping[Tuple[str, str], Mapping[str, Any]],
) -> Dict[str, Any]:
    """Return the read-only dry-run plan: frontier + the driver each tuple would dispatch.

    ``--dry-run`` prints the frontier and, for each ready tuple, the driver that
    *would* be dispatched — and dispatches nothing (``dispatched: 0``,
    ``dry_run: true``). The plan rows are stable-sorted for deterministic output.
    """
    rows: List[Dict[str, Any]] = []
    for row in sorted(frontier, key=lambda r: (r["entity"], r["next_phase"])):
        key = (row["entity"], row["next_phase"])
        driver = resolved_drivers.get(key, {})
        rows.append(
            {
                "entity": row["entity"],
                "next_phase": row["next_phase"],
                "driver": driver.get("driver"),
                "driver_kind": driver.get("driver_kind"),
            }
        )
    return {"plan": rows, "dispatched": 0, "dry_run": True}


def apply_until(
    dispatch_set: Sequence["DispatchUnit"],
    until_phase: Optional[str],
    phase_order: Sequence[str],
) -> List["DispatchUnit"]:
    """Drop units whose ``next_phase`` is past ``until_phase`` (``--until`` gate).

    ``--until <PHASE>`` stops each entity at the target phase: a unit whose next
    phase sits at or before ``until_phase`` in ``phase_order`` is kept; a unit
    whose next phase is beyond the target is dropped (the entity has reached its
    requested stop point). ``until_phase is None`` keeps the whole set. A
    ``next_phase`` not in ``phase_order`` is conservatively kept (the prose, which
    knows the entity type's enum, is the authority — the helper never silently
    drops an unrecognized phase).
    """
    if until_phase is None:
        return list(dispatch_set)
    try:
        target_index = list(phase_order).index(until_phase)
    except ValueError:
        return list(dispatch_set)
    kept: List["DispatchUnit"] = []
    for unit in dispatch_set:
        try:
            idx = list(phase_order).index(unit.next_phase)
        except ValueError:
            kept.append(unit)  # unknown phase: keep, do not silently drop
            continue
        if idx <= target_index:
            kept.append(unit)
    return kept


def summary(
    advanced: Sequence[str],
    skipped: Sequence[str],
    blocked: Sequence[Mapping[str, Any]],
    dispatched: int,
    dry_run: bool,
) -> Dict[str, Any]:
    """Shape the structured JSON summary the skill emits on stdout.

    Keys: ``advanced`` (entity ids that advanced a phase), ``skipped`` (probe
    already held — stamped, not dispatched), ``blocked`` (entity + reason records,
    every exclusion visible — Principle 6), ``dispatched`` (subagent/CLI dispatch
    count; ``0`` under ``--dry-run``), ``dry_run``, and at-a-glance ``counts``.
    """
    return {
        "advanced": list(advanced),
        "skipped": list(skipped),
        "blocked": list(blocked),
        "dispatched": dispatched,
        "dry_run": dry_run,
        "counts": {
            "advanced": len(advanced),
            "skipped": len(skipped),
            "blocked": len(blocked),
        },
    }


def project_status_descriptor(backend: str) -> Dict[str, Any]:
    """Describe the ``project_status`` call the prose runs each turn — not a write.

    Backend projection is the engine's only write path to a task backend; the
    helper stays pure (no I/O — Principle 3) and only *describes* the call: the
    ``project_status`` CLI with the resolved ``--backend`` selector. The SKILL.md
    prose executes it each turn to project phase-status + edges (``StatusSink``).
    """
    return {
        "cli": "project_status",
        "backend": backend,
        "writes_directly": False,
    }
