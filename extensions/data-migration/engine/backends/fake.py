"""In-memory fake backend — the reference implementation and engine-test double.

``FakeBackend`` implements all three roles (``EntitySource``, ``StatusSink``,
``EntityRegistrar``) entirely in memory and records every mutating call in
``call_log`` so engine specs can assert on the calls their code makes.

It holds no filesystem/network state. Validation mirrors the contract: every
entity id is checked via :func:`validate_entity_id`; ``upsert_status`` rejects a
state outside the ``PhaseState`` enum and ``set_blocked_reason`` rejects a reason
outside the ``BlockedReason`` enum — both with ``INVALID_STATE`` (there is no
separate ``INVALID_REASON`` code).
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Set, Tuple

from .errors import INVALID_STATE, BackendError
from .roles import EdgeResult, RegisterResult
from .types import (
    BlockedReason,
    DependencyEdge,
    EntityRecord,
    PhaseState,
    validate_entity_id,
    validate_metadata,
)

_VALID_STATES = {s.value for s in PhaseState}
_VALID_REASONS = {r.value for r in BlockedReason}


class FakeBackend:
    """A backend-agnostic in-memory adapter satisfying ``BackendAdapter``."""

    def __init__(self) -> None:
        self._entities: Dict[str, EntityRecord] = {}
        self._edges: Set[DependencyEdge] = set()
        # call_log entries are (method_name, payload) tuples for engine-test asserts.
        self.call_log: List[Tuple[str, object]] = []

    # -- EntityRegistrar ---------------------------------------------------

    def register_entities(self, entities: Iterable[EntityRecord]) -> RegisterResult:
        entities = list(entities)
        result = RegisterResult()
        for ent in entities:
            validate_entity_id(ent.id)
            validate_metadata(ent.metadata)
            for up in ent.upstreams:
                validate_entity_id(up)
        for ent in entities:
            existing = self._entities.get(ent.id)
            if existing is not None and existing == ent:
                # Re-registering identical state is a no-op (dedupe by id).
                result.unchanged.append(ent.id)
            elif existing is not None:
                # Update in place; still reported as unchanged (no duplicate).
                self._entities[ent.id] = ent
                result.unchanged.append(ent.id)
            else:
                self._entities[ent.id] = ent
                result.created.append(ent.id)
        self.call_log.append(("register_entities", [e.id for e in entities]))
        return result

    def create_edges(self, edges: Iterable[DependencyEdge]) -> EdgeResult:
        edges = list(edges)
        result = EdgeResult()
        for edge in edges:
            validate_entity_id(edge.from_)
            validate_entity_id(edge.to)
        for edge in edges:
            if edge in self._edges:
                result.unchanged.append(edge)
            else:
                self._edges.add(edge)
                result.created.append(edge)
        self.call_log.append(("create_edges", list(edges)))
        return result

    # -- EntitySource ------------------------------------------------------

    def list_entities(self) -> List[EntityRecord]:
        # Read-only — not recorded in call_log.
        return list(self._entities.values())

    # -- StatusSink --------------------------------------------------------

    def upsert_status(self, entity_id: str, phase: str, state: str) -> None:
        validate_entity_id(entity_id)
        if state not in _VALID_STATES:
            raise BackendError(INVALID_STATE, state)
        rec = self._require_entity(entity_id)
        # Clear a stale blocked_reason when leaving the blocked state.
        new_reason = rec.blocked_reason if state == PhaseState.BLOCKED.value else None
        unchanged = (
            rec.phase_status == phase
            and rec.state == state
            and rec.blocked_reason == new_reason
        )
        rec.phase_status = phase
        rec.state = state
        rec.blocked_reason = new_reason
        # Record even no-op calls so the call log is a faithful trace; idempotency
        # is about the resulting state, not about suppressing the log entry.
        self.call_log.append(("upsert_status", (entity_id, phase, state, unchanged)))

    def set_blocked_reason(self, entity_id: str, reason: str) -> None:
        validate_entity_id(entity_id)
        if reason not in _VALID_REASONS:
            raise BackendError(INVALID_STATE, reason)
        rec = self._require_entity(entity_id)
        rec.blocked_reason = reason
        self.call_log.append(("set_blocked_reason", (entity_id, reason)))

    def sync_edges(self, edges: Iterable[DependencyEdge]) -> None:
        target = set(edges)
        for edge in target:
            validate_entity_id(edge.from_)
            validate_entity_id(edge.to)
        # Converge: add missing, remove stale — not additive-only.
        self._edges = set(target)
        self.call_log.append(("sync_edges", list(target)))

    # -- helpers -----------------------------------------------------------

    def _require_entity(self, entity_id: str) -> EntityRecord:
        rec = self._entities.get(entity_id)
        if rec is None:
            # Status writes target a registered entity; an unknown id is a
            # malformed reference for this in-memory substrate.
            raise BackendError(INVALID_STATE, f"unknown entity {entity_id}")
        return rec

    # Convenience for tests/conformance: the live edge set.
    def edges(self) -> Set[DependencyEdge]:
        return set(self._edges)
