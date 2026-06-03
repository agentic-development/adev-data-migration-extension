"""Named error codes and the exit-code convention for the lifecycle log.

Every lifecycle-log failure surfaces as a :class:`LifecycleError` carrying a named
``code``, a human-readable ``message``, and an ``exit_code`` following the
engine-wide convention (0 affirmative, 1 determinable-negative, 2 named fail-fast,
3 undeterminable). This mirrors :mod:`phase_contract_errors` so callers match on a
stable ``CODE:message`` rendering, never on message text.

Constitution Principle 6 ("Fail visibly, never silently"): a failure always carries
exactly one named code; non-zero exits make tolerated and fatal faults visible.

Constitution Principle 4 ("Credentials by name only") and the spec's bounded-echo
rule: any value surfaced in an error message MUST pass through :func:`bound_echo`
(re-exported from :mod:`phase_contract_errors`). Evidence blobs and probe ``command``
argv are never echoed — only entity/phase identifiers locate a failure.
"""

from __future__ import annotations

# Re-export the shared bounded-echo helper and the canonical PATH_ESCAPE code so the
# lifecycle CLIs surface path escapes with the same code as the phase-contract core
# (single source of truth — PATH_ESCAPE is not redefined here).
from phase_contract_errors import PATH_ESCAPE, bound_echo

__all__ = [
    "LifecycleError",
    "bound_echo",
    "PATH_ESCAPE",
    "UNKNOWN_PHASE",
    "UNKNOWN_ENTITY_TYPE",
    "INVALID_ENTITY_ID",
    "EVIDENCE_TOO_LARGE",
    "INVALID_EVIDENCE",
    "LOG_APPEND_ERROR",
    "LOG_LAST_LINE_CORRUPT",
    "PROBE_EXEC_ERROR",
    "DEPENDENCY_CYCLE",
    "ENTITY_SET_TOO_LARGE",
    "DEFAULT_EXIT_CODE",
]

# ---------------------------------------------------------------------------
# Named error-code constants. The string value equals the identifier so that the
# rendered ``CODE:message`` form is stable and greppable.
# ---------------------------------------------------------------------------

# stamp: contract membership
UNKNOWN_PHASE = "UNKNOWN_PHASE"
UNKNOWN_ENTITY_TYPE = "UNKNOWN_ENTITY_TYPE"

# next_action: entity-id (slug) charset/length validation before token substitution
# (driver-resolution SEC-DR-1). A malformed entity_type still maps to the canonical
# UNKNOWN_ENTITY_TYPE above; INVALID_ENTITY_ID is for a bad/oversized {slug}.
INVALID_ENTITY_ID = "INVALID_ENTITY_ID"

# stamp: evidence bounding
EVIDENCE_TOO_LARGE = "EVIDENCE_TOO_LARGE"
INVALID_EVIDENCE = "INVALID_EVIDENCE"

# log append / read integrity
LOG_APPEND_ERROR = "LOG_APPEND_ERROR"
LOG_LAST_LINE_CORRUPT = "LOG_LAST_LINE_CORRUPT"

# probe execution
PROBE_EXEC_ERROR = "PROBE_EXEC_ERROR"

# dependency_graph (cross-entity layer): a directed cycle in the depends_on graph,
# and an entity set exceeding the configured cap. Both are named fail-fast (exit 2);
# no partial frontier is emitted (spec Postconditions).
DEPENDENCY_CYCLE = "DEPENDENCY_CYCLE"
ENTITY_SET_TOO_LARGE = "ENTITY_SET_TOO_LARGE"

# Named fail-fast failures map to exit code 2 under the 0/1/2/3 convention.
DEFAULT_EXIT_CODE = 2


class LifecycleError(Exception):
    """A named, exit-coded lifecycle-log failure.

    Renders as ``CODE:message`` so failures are visible and matchable by code. The
    default ``exit_code`` is 2 (named fail-fast); callers that need a distinct exit
    (e.g. probe ``not-probeable`` → 3) pass it explicitly.
    """

    def __init__(self, code: str, message: str = "", exit_code: int = DEFAULT_EXIT_CODE):
        self.code = code
        self.message = message
        self.exit_code = exit_code
        super().__init__(f"{code}:{message}")

    def __str__(self) -> str:
        return f"{self.code}:{self.message}"
