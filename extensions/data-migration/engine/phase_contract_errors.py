"""Named error codes and the exit-code convention for the phase-contract core.

Every phase-contract failure surfaces as a :class:`ContractError` carrying a named
``code``, a human-readable ``message``, and an ``exit_code`` following the
engine-wide convention (0 success, 1 usage/argument error, 2 validation failure,
3 reserved). Validation failures — the only failures this module raises — use exit
code 2, mirroring ``backends/errors.py``.

Constitution Principle 6 ("Fail visibly, never silently"): a failure always carries
exactly one named code; callers match on ``code``, never on message text.

Constitution Principle 4 ("Credentials by name only") and the spec's bounded-echo
rule: any contract value surfaced in an error message or summary MUST pass through
:func:`bound_echo` (<=128 chars, printable-only). A driver/probe ``command`` array
is **never** echoed — only the entity-type and phase name identify a location — so
a credential-bearing argv can never leak through an error string.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Named error-code constants. The string value equals the identifier so that the
# rendered ``CODE:message`` form is stable and greppable.
# ---------------------------------------------------------------------------

# Schema / structure
UNSUPPORTED_SCHEMA_VERSION = "UNSUPPORTED_SCHEMA_VERSION"
NO_ENTITY_TYPES = "NO_ENTITY_TYPES"
EMPTY_PHASE_LIST = "EMPTY_PHASE_LIST"
DUPLICATE_PHASE_NAME = "DUPLICATE_PHASE_NAME"
INVALID_PHASE_NAME = "INVALID_PHASE_NAME"
INVALID_ENTITY_TYPE_NAME = "INVALID_ENTITY_TYPE_NAME"

# Driver / probe binding
MISSING_DRIVER = "MISSING_DRIVER"
INVALID_DRIVER_KIND = "INVALID_DRIVER_KIND"
INVALID_PROBE = "INVALID_PROBE"
MISSING_COMMAND = "MISSING_COMMAND"

# Dependencies
UNKNOWN_GATE_PHASE = "UNKNOWN_GATE_PHASE"

# Parse / size / path
CONTRACT_TOO_LARGE = "CONTRACT_TOO_LARGE"
CONTRACT_PARSE_ERROR = "CONTRACT_PARSE_ERROR"
PATH_ESCAPE = "PATH_ESCAPE"

# Validation failures map to exit code 2 under the 0/1/2/3 convention.
DEFAULT_EXIT_CODE = 2

# Maximum length of any echoed contract value (spec bounded-echo rule).
MAX_ECHO_LEN = 128


def bound_echo(value: object) -> str:
    """Render a contract value safe for inclusion in an error message or summary.

    The result is at most :data:`MAX_ECHO_LEN` characters and contains only
    printable characters (non-printables — control chars, NULs, newlines — are
    stripped). Callers MUST route every contract-derived value through this helper
    before surfacing it, and MUST NOT pass a driver/probe ``command`` array here:
    command contents are never echoed (Principle 4, no credential leakage).
    """
    text = "" if value is None else str(value)
    # Strip non-printable characters (keeps spaces, drops control chars/NULs).
    cleaned = "".join(ch for ch in text if ch.isprintable())
    if len(cleaned) > MAX_ECHO_LEN:
        return cleaned[:MAX_ECHO_LEN]
    return cleaned


class ContractError(Exception):
    """A named, exit-coded phase-contract failure.

    Renders as ``CODE:message`` so failures are visible and matchable by code.
    """

    def __init__(self, code: str, message: str = "", exit_code: int = DEFAULT_EXIT_CODE):
        self.code = code
        self.message = message
        self.exit_code = exit_code
        super().__init__(f"{code}:{message}")

    def __str__(self) -> str:
        return f"{self.code}:{self.message}"
