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
from .beads import BeadsBackend
from .conformance import run_conformance
from .errors import (
    BACKEND_PROJECTION_ERROR,
    INVALID_ENTITY_ID,
    INVALID_METADATA,
    INVALID_STATE,
    STATUS_SINK_UNAVAILABLE,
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
    validate_metadata,
)

__all__ = [
    # errors
    "BackendError",
    "UNKNOWN_BACKEND",
    "INVALID_ENTITY_ID",
    "INVALID_METADATA",
    "INVALID_STATE",
    "STATUS_SINK_UNAVAILABLE",
    "BACKEND_PROJECTION_ERROR",
    # types
    "EntityRecord",
    "DependencyEdge",
    "PhaseState",
    "BlockedReason",
    "validate_entity_id",
    "validate_metadata",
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
    "BeadsBackend",
    # factory
    "resolve_backend",
    "BackendConfig",
    # conformance
    "run_conformance",
]
