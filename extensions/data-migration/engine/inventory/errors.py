"""Named error codes and the exit-code convention for the inventory store.

Every store failure surfaces as a :class:`StoreError` carrying a named ``code``, a
human-readable ``message``, and an ``exit_code`` following the engine-wide
convention (0 success/no-op, 1 usage/argument error, 2 validation/fail-fast). The
store raises only validation/fail-fast failures, which use exit code 2 — mirroring
``phase_contract_errors.py`` and ``backends/errors.py``.

Constitution Principle 6 ("Fail visibly, never silently"): a failure always carries
exactly one named code; callers match on ``code``, never on message text.

Constitution Principle 4 ("Credentials by name only") / the bounded-echo rule: any
value surfaced in an error message is routed through ``bound_echo`` (<=128 chars,
printable-only). ``metadata`` values are opaque and never echoed, so a literal token
written into the bag can never leak through an error string.
"""

from __future__ import annotations

# Reuse the phase-contract bounded-echo helper rather than duplicate it (single
# definition of the <=128-char printable-only rule across the engine).
from phase_contract_errors import bound_echo

# Re-export the engine-wide canonical cycle code rather than re-derive the string,
# so the inventory write surface and the lifecycle layer agree by identity (one
# named code per failure mode, matched by code not message — Principle 6).
from lifecycle_errors import DEPENDENCY_CYCLE

# ---------------------------------------------------------------------------
# Named error-code constants. The string value equals the identifier so that the
# rendered ``CODE:message`` form is stable and greppable.
# ---------------------------------------------------------------------------
DUPLICATE_ENTITY_ID = "DUPLICATE_ENTITY_ID"
INVALID_ENTITY_ID = "INVALID_ENTITY_ID"
INVALID_METADATA = "INVALID_METADATA"
INVALID_NODE_TYPE = "INVALID_NODE_TYPE"
MALFORMED_JSONL = "MALFORMED_JSONL"
SCHEMA_MIGRATION_FAILED = "SCHEMA_MIGRATION_FAILED"
# Raised when a rustworkx-only extended algorithm is invoked on a backend that does
# not provide it (e.g. the stdlib backend). Fail visibly (Principle 6) naming the
# unsupported algorithm rather than returning a wrong/empty answer. Exit code 2.
BACKEND_UNSUPPORTED = "BACKEND_UNSUPPORTED"
# Raised when a backend is force-selected but unavailable (e.g. force rustworkx with
# rustworkx not installed) or an unknown backend name is forced. Named, no silent
# fallback (Principle 1: hard-stop on an unresolved selection). Exit code 2.
BACKEND_UNAVAILABLE = "BACKEND_UNAVAILABLE"
# Raised by the read CLI (``inventory_query``) when a verb targets an entity id that is
# not present in the graph. Fail visibly naming the missing id rather than emitting an
# empty/ambiguous result (Principle 6). Exit code 2.
ENTITY_NOT_FOUND = "ENTITY_NOT_FOUND"
# Raised by the write CLI (``inventory_write set-metadata``) when a metadata value
# matches a high-confidence secret pattern. ``metadata`` must hold credential *names*
# only (Principle 4); rather than silently committing a literal token, fail visibly.
# Exit code 2; the suspected value is never echoed verbatim.
METADATA_SECRET_SUSPECTED = "METADATA_SECRET_SUSPECTED"

# Validation / fail-fast failures map to exit code 2 under the 0/1/2 convention.
DEFAULT_EXIT_CODE = 2

__all__ = [
    "DUPLICATE_ENTITY_ID",
    "INVALID_ENTITY_ID",
    "INVALID_METADATA",
    "INVALID_NODE_TYPE",
    "MALFORMED_JSONL",
    "SCHEMA_MIGRATION_FAILED",
    "BACKEND_UNSUPPORTED",
    "BACKEND_UNAVAILABLE",
    "ENTITY_NOT_FOUND",
    "DEPENDENCY_CYCLE",
    "METADATA_SECRET_SUSPECTED",
    "DEFAULT_EXIT_CODE",
    "StoreError",
    "bound_echo",
]


class StoreError(Exception):
    """A named, exit-coded inventory-store failure.

    Renders as ``CODE:message`` so failures are visible and matchable by code. The
    message is bounded + printable-only via :func:`bound_echo` so an oversize or
    control-char-bearing value (e.g. an offending id) cannot break the rendered form.
    """

    def __init__(self, code: str, message: str = "", exit_code: int = DEFAULT_EXIT_CODE):
        self.code = code
        self.message = bound_echo(message)
        self.exit_code = exit_code
        super().__init__(f"{code}:{self.message}")

    def __str__(self) -> str:
        return f"{self.code}:{self.message}"
