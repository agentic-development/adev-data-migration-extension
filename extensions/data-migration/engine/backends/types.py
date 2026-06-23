"""Cross-adapter data shapes, phase/blocked enums, and entity-id validation.

These are the backend-agnostic records every adapter maps to/from its vendor
representation. The ``<entity_type>:<slug>`` id is the cross-adapter key, matching
the engine's entity-id format.

Id grammar (normative, from the spec):
    id          := entity_type ":" slug
    entity_type := ^[a-z][a-z0-9_]*$
    slug        := ^[a-z0-9_\\-]+$
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional

from .errors import INVALID_ENTITY_ID, INVALID_METADATA, BackendError

# Two-part entity-id grammar. A single anchored pattern enforces exactly one
# colon, a lowercase-leading entity_type, and a non-empty slug.
_ENTITY_TYPE_RE = r"[a-z][a-z0-9_]*"
_SLUG_RE = r"[a-z0-9_\-]+"
_ENTITY_ID_RE = re.compile(rf"^{_ENTITY_TYPE_RE}:{_SLUG_RE}$")

# Echoed-id bound in INVALID_ENTITY_ID messages (spec: bounded to 128 chars).
_ID_ECHO_LIMIT = 128


class PhaseState(Enum):
    """The state a single (entity, phase) projection may hold."""

    DONE = "done"
    BLOCKED = "blocked"
    IN_PROGRESS = "in-progress"


class BlockedReason(Enum):
    """Enumerated ``phase_blocked`` codes the engine emits.

    A non-enumerated reason is rejected with ``INVALID_STATE`` (there is no
    separate ``INVALID_REASON`` code) — see the spec's Behaviors block.
    """

    UPSTREAM_NOT_READY = "upstream-not-ready"
    DANGLING_UPSTREAM = "dangling-upstream"
    NO_DRIVER = "no-driver"


@dataclass
class EntityRecord:
    """A migration entity as a backend stores/serves it.

    ``id`` is the ``<entity_type>:<slug>`` cross-adapter key. ``upstreams`` lists
    upstream entity ids. The optional projection fields (``phase_status``,
    ``state``, ``blocked_reason``) are populated by ``StatusSink`` writes.
    """

    id: str
    entity_type: str
    upstreams: List[str] = field(default_factory=list)
    phase_status: Optional[str] = None
    state: Optional[str] = None
    blocked_reason: Optional[str] = None
    # Opaque, additive consumer bag; defaults to {} so legacy construction and
    # legacy persisted records both read as empty (back-compat). The engine never
    # reads its keys (Principle 3); the only guard is JSON-serializability.
    metadata: Dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class DependencyEdge:
    """A ``depends_on`` relation from a downstream entity to an upstream one.

    Frozen + hashable so the edge set dedupes by ``(from_, to)``. ``from_`` is
    spelled with a trailing underscore because ``from`` is a Python keyword; the
    wire/spec field name is ``from``.
    """

    from_: str
    to: str


def validate_entity_id(entity_id: str) -> str:
    """Return ``entity_id`` unchanged if it matches ``<entity_type>:<slug>``.

    Raises ``BackendError(INVALID_ENTITY_ID, ...)`` (exit 2) otherwise, echoing
    the offending id bounded to 128 chars so the failure is visible but bounded.
    """

    if not isinstance(entity_id, str) or not _ENTITY_ID_RE.match(entity_id):
        echo = "" if not isinstance(entity_id, str) else entity_id[:_ID_ECHO_LIMIT]
        raise BackendError(INVALID_ENTITY_ID, echo)
    return entity_id


def validate_metadata(metadata: Dict[str, object]) -> Dict[str, object]:
    """Return ``metadata`` unchanged if every value is JSON-serializable.

    Raises ``BackendError(INVALID_METADATA, <key>)`` (exit 2) naming the first
    offending key. The bag is never inspected for semantics — only that it
    round-trips through JSON (Principle 6: a non-serializable value fails
    visibly, never silently coerced or dropped). Mirrors the inventory store's
    ``_validate_metadata`` so the canonical record and the store agree.
    """

    for key, value in metadata.items():
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            raise BackendError(INVALID_METADATA, str(key)) from None
    return metadata
