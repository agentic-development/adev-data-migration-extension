"""``next_action`` CLI: the read-only per-entity "what next, and who drives it?" resolver.

For an entity at its current phase (read fresh via the lifecycle log), ``next_action``
computes the contract's successor phase, resolves the driver bound to
``(entity_type, next_phase)`` via the ``SKILL_BY_PHASE`` projection, and emits a
**tagged-union** result with the driver ``command`` argv positionally token-substituted
for the entity. It is read-only and recomputes from disk every call (constitution:
"Disk + backend are the only truth"); two calls with no intervening ``stamp`` return
byte-identical output.

It **never invents a driver** (constitution Principle 1, delegation-only): an
``(entity_type, next_phase)`` with no binding resolves to ``status: unresolved`` and a
hard-stop (exit 3), distinct from a determinable success (0) or a named fail-fast (2).

Token substitution + execution safety (SEC-DR-1): ``{slug}`` and ``{entity_type}`` are
each charset- and length-validated before substitution; ``{entity}`` is the compound
``<entity_type>:<slug>`` composed from the two validated parts. Substitution is
**positional into the argv list** (each token replaces a whole/partial argv element by
string replacement) and the returned ``command`` **MUST be executed with ``shell=False``**
— callers MUST NOT join the argv into a single string or pass it to a shell. This is the
same obligation ``probe_phase`` carries; it is what makes positional substitution safe.

This is a read-only command and writes nothing, so there is no ``--dry-run`` flag.

Exit-code convention (engine-wide):
  * ready / terminal → 0
  * named error      → 2 (``UNKNOWN_ENTITY_TYPE`` / ``INVALID_ENTITY_ID`` / ``PATH_ESCAPE`` / ...)
  * unresolved       → 3 (no driver bound for ``(entity_type, next_phase)`` — never a fabricated fallback)

Usage::

    python next_action.py --entity <entity_type>:<slug> \\
        [--project-root .] [--log-dir .context-index/lifecycle-state] \\
        [--contract contracts/migration-phases.yaml]
"""

from __future__ import annotations

from lifecycle_errors import UNKNOWN_ENTITY_TYPE, LifecycleError, bound_echo
from phase_contract import skill_by_phase

P_UNKNOWN = "P_UNKNOWN"


def next_phase(contract: dict, entity_type: str, current_phase: str) -> str | None:
    """Return the entity type's successor phase after ``current_phase``, or ``None``.

    ``current_phase == P_UNKNOWN`` yields the first phase in the type's ordered enum.
    A non-terminal phase yields the next phase by enum order. The terminal phase yields
    ``None``. Raises :class:`LifecycleError` (``UNKNOWN_ENTITY_TYPE``, exit 2) when the
    entity type is absent from the contract.

    Phase-name *format* is NOT re-validated here — that is delegated to the contract
    loader (single canonical source; see the spec Preconditions).
    """
    entity_types = contract["entity_types"]
    if entity_type not in entity_types:
        raise LifecycleError(UNKNOWN_ENTITY_TYPE, bound_echo(entity_type))

    phases = entity_types[entity_type]["phases"]
    if current_phase == P_UNKNOWN:
        return phases[0]["name"]

    for phase in phases:
        if phase["name"] == current_phase:
            successor_index = phase["index"] + 1
            if successor_index < len(phases):
                return phases[successor_index]["name"]
            return None  # terminal phase
    # current_phase is not a member of this type's enum: treat as terminal-unknown.
    # The loader validates stamped phases, so a non-member here is a stale read; the
    # safe, visible behavior is to report no successor (caller emits terminal/unresolved
    # by branch). We return None rather than fabricate a phase.
    return None


def resolve_driver(contract: dict, entity_type: str, phase: str) -> dict | None:
    """Return the ``{name, kind, command}`` driver bound to ``(entity_type, phase)``.

    Projects ``SKILL_BY_PHASE`` over the (already-validated) contract and looks up the
    tuple. Returns ``None`` when no binding exists — the caller maps ``None`` to the
    ``unresolved`` hard-stop (exit 3). This function **never fabricates a fallback
    driver** (constitution Principle 1, delegation-only); it only reports presence or
    absence of a binding.
    """
    sbp = skill_by_phase(contract)
    return sbp.get((entity_type, phase))
