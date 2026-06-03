"""Backend abstraction for the migration engine.

This package defines the backend-agnostic contract surface the engine and skills
depend on: the named error codes, the cross-adapter data shapes, the three role
Protocols, the in-memory fake adapter, the ``resolve_backend`` factory, and the
reusable adapter-conformance suite. Concrete adapters (adev-native, beads)
implement these roles in sibling modules.

The public surface is re-exported here so consumers import from ``backends``
rather than reaching into submodules. Re-exports are added as each task lands.
"""

from __future__ import annotations

from .adev_native import AdevNativeBackend
from .conformance import run_conformance
from .errors import (
    INVALID_ENTITY_ID,
    INVALID_STATE,
    UNKNOWN_BACKEND,
    BackendError,
)
from .factory import BackendConfig, resolve_backend
from .fake import FakeBackend
from .roles import (
    BackendAdapter,
    EdgeResult,
    EntityRegistrar,
    EntitySource,
    RegisterResult,
    StatusSink,
)
from .types import (
    BlockedReason,
    DependencyEdge,
    EntityRecord,
    PhaseState,
    validate_entity_id,
)

__all__ = [
    # errors
    "BackendError",
    "UNKNOWN_BACKEND",
    "INVALID_ENTITY_ID",
    "INVALID_STATE",
    # types
    "EntityRecord",
    "DependencyEdge",
    "PhaseState",
    "BlockedReason",
    "validate_entity_id",
    # roles
    "EntitySource",
    "StatusSink",
    "EntityRegistrar",
    "BackendAdapter",
    "RegisterResult",
    "EdgeResult",
    # adapters
    "FakeBackend",
    "AdevNativeBackend",
    # factory
    "resolve_backend",
    "BackendConfig",
    # conformance
    "run_conformance",
]
