"""Named error codes and the exit-code convention for the backend abstraction.

Every backend failure surfaces as a :class:`BackendError` carrying a named ``code``,
a human-readable ``message``, and an ``exit_code`` following the engine-wide
convention (0 success, 1 usage/argument error, 2 validation failure, 3 reserved).
Validation failures — the only failures this module raises — use exit code 2.

Constitution Principle 6 ("Fail visibly, never silently"): a failure always carries
exactly one named code; callers match on ``code``, never on message text.
"""

from __future__ import annotations

# Named error-code constants. The string value equals the identifier so that the
# rendered ``CODE:message`` form is stable and greppable.
UNKNOWN_BACKEND = "UNKNOWN_BACKEND"
INVALID_ENTITY_ID = "INVALID_ENTITY_ID"
INVALID_STATE = "INVALID_STATE"
# A non-JSON-serializable value in an EntityRecord.metadata bag (the bag is
# opaque; serializability is its only guard). Mirrors inventory/errors.py.
INVALID_METADATA = "INVALID_METADATA"

# adev-native (and other live-backend) adapter codes.
# STATUS_SINK_UNAVAILABLE: the backend (e.g. getIssueManager) could not be
#   instantiated — missing manifest / unresolvable task backend.
# ENTITY_SOURCE_UNAVAILABLE: the read side (EntitySource.list_entities) could not
#   be reached — symmetric with STATUS_SINK_UNAVAILABLE on the projection side; the
#   cross-entity layer (dependency_graph) raises it when entity enumeration fails.
# BACKEND_PROJECTION_ERROR: a runtime backend call failed; the message carries a
#   bounded (<=128 char) <entity-or-edge> suffix and never a raw exception/token.
STATUS_SINK_UNAVAILABLE = "STATUS_SINK_UNAVAILABLE"
ENTITY_SOURCE_UNAVAILABLE = "ENTITY_SOURCE_UNAVAILABLE"
BACKEND_PROJECTION_ERROR = "BACKEND_PROJECTION_ERROR"

# Validation failures map to exit code 2 under the 0/1/2/3 convention.
DEFAULT_EXIT_CODE = 2


class BackendError(Exception):
    """A named, exit-coded backend failure.

    Renders as ``CODE:message`` so failures are visible and matchable by code.
    """

    def __init__(self, code: str, message: str = "", exit_code: int = DEFAULT_EXIT_CODE):
        self.code = code
        self.message = message
        self.exit_code = exit_code
        super().__init__(f"{code}:{message}")

    def __str__(self) -> str:
        return f"{self.code}:{self.message}"
