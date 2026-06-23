"""Backend status projection — the engine's one-way, idempotent write path.

This library is the projection counterpart of the read-side ``dependency_graph``
frontier. It derives the **desired** backend view purely from the lifecycle log +
phase contract — each entity's ``(current_phase, state, reason?)`` and the
``{from, to}`` ``depends_on`` edge set — then diffs that against the backend's
current ``list_entities()`` / edge view and emits **only the changed**
``StatusSink`` mutations (``upsert_status`` / ``set_blocked_reason`` / ``sync_edges``).

Design invariants (constitution + spec):

* **Single writer per derived state.** This is the ONLY write path to backend
  status/edges. It performs no other backend mutation.
* **Backend-agnostic by contract (Principle 3).** All writes go through the
  ``StatusSink`` role; no concrete backend is named here. The entity registry is
  read through the ``EntitySource`` role.
* **Disk + backend are the only truth / idempotency (Principle 2).** The desired
  view is recomputed from disk every call; a second run with no lifecycle change
  issues zero mutations.
* **Fail visibly, never silently (Principle 6).** Every ``phase_blocked`` reason
  is projected as ``state="blocked"`` + the enumerated reason code passed verbatim
  to ``set_blocked_reason`` — never dropped.

Status mapping (spec Acceptance Criteria 1-2):

* ``blocked`` — the entity is in ``phase_blocked`` (per
  ``dependency_graph.compute_blocked``); the enumerated ``BlockedReason`` is passed
  verbatim. Precedence ``dangling-upstream > no-driver > upstream-not-ready`` is the
  classifier's, inherited unchanged.
* ``done`` — not blocked AND the phase-reached probe reports the current phase
  reached.
* ``in-progress`` — not blocked AND the current phase is not yet reached.

The phase-reached decision is delegated to an injected ``probe`` callable
``probe(project_root, log_dir, contract, entity_id, phase) -> bool`` so the library
(and its tests) never spawn a subprocess. The CLI driver supplies a probe backed by
``probe_phase``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

import dependency_graph as dg
from backends.errors import BACKEND_PROJECTION_ERROR, BackendError
from backends.roles import EntitySource, StatusSink
from backends.types import (
    BlockedReason,
    PhaseState,
    validate_entity_id,
)
from lifecycle_errors import bound_echo

# A probe callable: does ``entity_id`` report ``phase`` reached? Read-only; never
# advances the lifecycle log.
Probe = Callable[[str, str, dict, str, str], bool]


@dataclass(frozen=True)
class DesiredStatus:
    """The desired projected status for one entity.

    ``state`` is a ``PhaseState`` value; ``reason`` is an enumerated
    ``BlockedReason`` value (only when ``state == "blocked"``), else ``None``.
    """

    phase: str
    state: str
    reason: Optional[str] = None


@dataclass
class ProjectionSummary:
    """Counts of the mutations a projection issued (for the CLI's JSON summary)."""

    status_upserts: int = 0
    blocked_reasons: int = 0
    edge_syncs: int = 0


# ---------------------------------------------------------------------------
# Desired-view derivation (pure: lifecycle log + contract only).
# ---------------------------------------------------------------------------


def _blocked_reason_for(entity_id: str, blocked: dict) -> Optional[str]:
    """Return the enumerated ``BlockedReason`` value for ``entity_id``, or ``None``.

    Mirrors the classifier's precedence (dangling > no-driver > upstream-not-ready),
    which is already enforced per-entity by ``compute_blocked`` placing each entity in
    exactly one list. The reason code is the enum **value**, passed verbatim.
    """
    if any(r["entity"] == entity_id for r in blocked["dangling_upstreams"]):
        return BlockedReason.DANGLING_UPSTREAM.value
    if any(r["entity"] == entity_id for r in blocked["no_driver"]):
        return BlockedReason.NO_DRIVER.value
    if any(r["entity"] == entity_id for r in blocked["upstream_not_ready"]):
        return BlockedReason.UPSTREAM_NOT_READY.value
    return None


def derive_desired_status(
    contract: dict,
    desired_source: EntitySource,
    project_root: str,
    log_dir: str,
    gate_phase: Optional[str],
    *,
    probe: Probe,
) -> Dict[str, DesiredStatus]:
    """Derive each entity's desired ``(phase, state, reason?)`` from disk.

    The entity set + topology come from ``desired_source`` — the **inventory store**
    (system of record), not the task backend. ``state = "blocked"`` (+ enumerated reason)
    iff the entity is in ``phase_blocked``; else ``"done"`` iff the injected ``probe``
    reports the current phase reached, else ``"in-progress"``. Entity ids are validated
    (``<=128`` chars) before projection. Terminal entities (no next phase) that are not
    blocked are projected as ``done`` at their current phase when the probe reports it
    reached, else ``in-progress`` — the same rule as any other entity.
    """
    entities = dg.load_entities(desired_source)
    blocked = dg.compute_blocked(
        contract, desired_source, project_root, log_dir, gate_phase
    )
    desired: Dict[str, DesiredStatus] = {}
    for ent in entities:
        entity_id = validate_entity_id(ent.id)
        cur = dg.current_phase(project_root, log_dir, entity_id)
        reason = _blocked_reason_for(entity_id, blocked)
        if reason is not None:
            desired[entity_id] = DesiredStatus(
                phase=cur, state=PhaseState.BLOCKED.value, reason=reason
            )
            continue
        reached = bool(probe(project_root, log_dir, contract, entity_id, cur))
        state = PhaseState.DONE.value if reached else PhaseState.IN_PROGRESS.value
        desired[entity_id] = DesiredStatus(phase=cur, state=state, reason=None)
    return desired


def derive_desired_edges(desired_source: EntitySource) -> set:
    """Derive the topology-only ``{from, to}`` ``depends_on`` edge set from upstreams.

    The topology comes from ``desired_source`` (the inventory store). Reuses
    ``dependency_graph.derive_edges``; ``required_upstream_phase`` is intentionally
    dropped (the gate stays engine-side — spec Acceptance Criterion 3).
    """
    entities = dg.load_entities(desired_source)
    return set(dg.derive_edges(entities))


# ---------------------------------------------------------------------------
# Current-view read (the backend's mirror, for the idempotency diff).
# ---------------------------------------------------------------------------


def _current_status(current_source: EntitySource) -> Dict[str, Tuple[Optional[str], Optional[str], Optional[str]]]:
    """Read the backend's current ``(phase, state, reason)`` per entity for diffing.

    ``current_source`` is the **task backend** — present-state, never topology truth —
    so the idempotency diff compares store-desired against backend-present.
    """
    out: Dict[str, Tuple[Optional[str], Optional[str], Optional[str]]] = {}
    for ent in current_source.list_entities():
        out[ent.id] = (ent.phase_status, ent.state, ent.blocked_reason)
    return out


def _current_edges(current_source: EntitySource) -> set:
    """Read the backend's current edge set, preferring a native ``edges()`` view.

    ``current_source`` is the task backend. When it does not expose an ``edges()``
    accessor, fall back to deriving edges from the served ``upstreams`` — so the diff is
    still backend-agnostic.
    """
    accessor = getattr(current_source, "edges", None)
    if callable(accessor):
        return set(accessor())
    return set(dg.derive_edges(current_source.list_entities()))


# ---------------------------------------------------------------------------
# Projection (diff desired vs current; emit only changed StatusSink calls).
# ---------------------------------------------------------------------------


def project_status_for(
    sink: StatusSink,
    desired: Dict[str, DesiredStatus],
    current: Dict[str, Tuple[Optional[str], Optional[str], Optional[str]]],
) -> Tuple[int, int]:
    """Emit ``upsert_status`` / ``set_blocked_reason`` for changed entities only.

    Returns ``(status_upserts, blocked_reasons)``. A StatusSink failure is wrapped as
    ``BackendError(BACKEND_PROJECTION_ERROR, <entity-id>)`` — the entity key only, never
    the sink's raw exception text (which may carry connection/credential detail).
    """
    status_upserts = 0
    blocked_reasons = 0
    for entity_id in sorted(desired):
        want = desired[entity_id]
        have = current.get(entity_id, (None, None, None))
        want_reason = want.reason if want.state == PhaseState.BLOCKED.value else None
        if (have[0], have[1], have[2]) == (want.phase, want.state, want_reason):
            continue  # no-op: backend already matches the desired view
        try:
            sink.upsert_status(entity_id, want.phase, want.state)
            status_upserts += 1
            if want.state == PhaseState.BLOCKED.value and want.reason is not None:
                sink.set_blocked_reason(entity_id, want.reason)
                blocked_reasons += 1
        except BackendError:
            raise
        except Exception as exc:  # noqa: BLE001 — any sink failure maps to one named code
            raise BackendError(
                BACKEND_PROJECTION_ERROR, bound_echo(entity_id)
            ) from exc
    return status_upserts, blocked_reasons


def project_edges(sink: StatusSink, desired_edges: set, current_edges: set) -> int:
    """Converge edges via ``sync_edges`` only when the derived set differs.

    Returns ``1`` if a ``sync_edges`` was issued, else ``0`` (idempotent no-op). A
    failure is surfaced as ``BACKEND_PROJECTION_ERROR:edges`` — the ``edges`` key only,
    never the raw backend message.
    """
    if desired_edges == current_edges:
        return 0
    try:
        sink.sync_edges(set(desired_edges))
    except BackendError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise BackendError(BACKEND_PROJECTION_ERROR, "edges") from exc
    return 1


def project(
    contract: dict,
    desired_source: EntitySource,
    current_source: EntitySource,
    sink: StatusSink,
    project_root: str,
    log_dir: str,
    gate_phase: Optional[str] = None,
    *,
    probe: Probe,
) -> ProjectionSummary:
    """Project the full lifecycle-derived view onto the backend, idempotently.

    Reads two distinct sources: the **desired** entity set/topology + status derive from
    ``desired_source`` (the inventory store, the system of record), while the **current**
    view derives from ``current_source`` (the task backend's present state). The diff
    compares store-truth against backend-present so the projection writes only the changed
    ``StatusSink`` mutations — pointing both at the same source would collapse the diff to
    zero mutations and break the projection.

    Runs status + edge projection, suppressing no-op mutations: a status/reason write is
    skipped when the backend already matches the desired ``(phase, state, reason)``; a
    ``sync_edges`` is skipped when the derived edge set already equals the current set.
    A second run with no lifecycle change issues zero mutations. Returns a
    :class:`ProjectionSummary` of the counts.

    ``gate_phase`` defaults to the contract's
    ``dependencies.default_required_upstream_phase`` when not supplied.
    """
    if gate_phase is None:
        gate_phase = (contract.get("dependencies") or {}).get(
            "default_required_upstream_phase"
        )

    desired = derive_desired_status(
        contract, desired_source, project_root, log_dir, gate_phase, probe=probe
    )
    current = _current_status(current_source)
    status_upserts, blocked_reasons = project_status_for(sink, desired, current)

    desired_edges = derive_desired_edges(desired_source)
    cur_edges = _current_edges(current_source)
    edge_syncs = project_edges(sink, desired_edges, cur_edges)

    return ProjectionSummary(
        status_upserts=status_upserts,
        blocked_reasons=blocked_reasons,
        edge_syncs=edge_syncs,
    )
