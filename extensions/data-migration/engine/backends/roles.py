"""Role Protocols and result shapes for the backend abstraction.

The engine and skills depend ONLY on these three role interfaces plus the
aggregate ``BackendAdapter``; concrete adapters (fake, adev-native, beads)
implement them. The Protocols are ``runtime_checkable`` so tests and the factory
can assert an adapter satisfies a role via ``isinstance``.

Signatures are normative (from the spec's Role interfaces block):

    EntitySource.list_entities() -> [EntityRecord]
    StatusSink.upsert_status(entity_id, phase, state)
    StatusSink.set_blocked_reason(entity_id, reason)
    StatusSink.sync_edges(edges)
    EntityRegistrar.register_entities(entities) -> RegisterResult
    EntityRegistrar.create_edges(edges) -> EdgeResult
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Protocol, runtime_checkable

from .types import DependencyEdge, EntityRecord


@dataclass
class RegisterResult:
    """Outcome of ``register_entities``: which ids were newly created vs unchanged."""

    created: List[str] = field(default_factory=list)
    unchanged: List[str] = field(default_factory=list)


@dataclass
class EdgeResult:
    """Outcome of ``create_edges``: which edges were newly created vs unchanged."""

    created: List[DependencyEdge] = field(default_factory=list)
    unchanged: List[DependencyEdge] = field(default_factory=list)


@runtime_checkable
class EntitySource(Protocol):
    """Read side: serve the entity registry."""

    def list_entities(self) -> List[EntityRecord]:
        ...


@runtime_checkable
class StatusSink(Protocol):
    """Projection side: persist phase status, blocked reasons, and converge edges."""

    def upsert_status(self, entity_id: str, phase: str, state: str) -> None:
        ...

    def set_blocked_reason(self, entity_id: str, reason: str) -> None:
        ...

    def sync_edges(self, edges: Iterable[DependencyEdge]) -> None:
        ...


@runtime_checkable
class EntityRegistrar(Protocol):
    """Scaffolding write side: register entities and create edges (idempotent)."""

    def register_entities(self, entities: Iterable[EntityRecord]) -> RegisterResult:
        ...

    def create_edges(self, edges: Iterable[DependencyEdge]) -> EdgeResult:
        ...


@runtime_checkable
class BackendAdapter(EntitySource, StatusSink, EntityRegistrar, Protocol):
    """Aggregate Protocol: an adapter implementing all three roles."""

    ...
