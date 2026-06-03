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

__all__ = [
    "DispatchUnit",
    "compute_dispatch_set",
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
