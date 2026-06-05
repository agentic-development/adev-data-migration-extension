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

import argparse
import json
import os
import re
import sys

from lifecycle_errors import (
    INVALID_ENTITY_ID,
    UNKNOWN_ENTITY_TYPE,
    LifecycleError,
    bound_echo,
)
from lifecycle_log import iter_events, last_transition
from path_safety import PathEscape
from phase_contract import load_contract, skill_by_phase
from phase_contract_errors import ContractError

DEFAULT_LOG_DIR = ".context-index/lifecycle-state"
P_UNKNOWN = "P_UNKNOWN"

# Exit codes (engine-wide convention). Named errors carry their own LifecycleError /
# ContractError / PathEscape exit_code (2); unresolved is a distinct hard-stop.
EXIT_OK = 0
EXIT_UNRESOLVED = 3

# The fixed adev macro chain a `pipeline`-kind driver expands into. `macro_next` is the
# first step in this list with no recorded per-phase macro sub-event — the resume point
# that lets `migrate-orchestrate` re-enter a partially-run macro at the correct step.
MACRO_CHAIN = ["specify", "review-specs", "plan", "route", "implement", "validate"]

# SEC-DR-1 charsets. ENTITY_TYPE_NAME_RE matches the contract loader's entity-type
# charset (single canonical source). SLUG_RE additionally permits '-' (kebab slugs).
ENTITY_TYPE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
SLUG_RE = re.compile(r"^[a-z0-9_\-]+$")
MAX_SLUG_LEN = 128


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


def validate_entity_parts(entity_type: str, slug: str) -> None:
    """Charset/length-validate the entity id parts BEFORE any token substitution.

    SEC-DR-1: a ``{slug}`` carrying a shell metacharacter or exceeding 128 chars, or an
    ``{entity_type}`` violating ``^[a-z][a-z0-9_]*$``, is rejected here — before any
    value reaches the argv. Raises :class:`LifecycleError` (exit 2):

    * malformed/oversized ``slug`` → ``INVALID_ENTITY_ID``
    * malformed ``entity_type``    → ``UNKNOWN_ENTITY_TYPE`` (canonical shared code)

    The echoed id is bounded via :func:`bound_echo` so an oversized or credential-shaped
    value is never reflected in full (Principle 4). Length is checked before charset so a
    huge string is rejected without scanning it.
    """
    if not ENTITY_TYPE_NAME_RE.match(entity_type):
        raise LifecycleError(UNKNOWN_ENTITY_TYPE, bound_echo(entity_type))
    if len(slug) > MAX_SLUG_LEN:
        raise LifecycleError(
            INVALID_ENTITY_ID, f"{bound_echo(slug)} (len {len(slug)} > {MAX_SLUG_LEN})"
        )
    if not SLUG_RE.match(slug):
        raise LifecycleError(INVALID_ENTITY_ID, bound_echo(slug))


def substitute_command(
    command: list[str], *, entity: str, slug: str, entity_type: str
) -> list[str]:
    """Positionally substitute the orchestrator tokens into each argv element.

    Mirrors :func:`probe_phase._substitute` exactly: each token replaces a whole/partial
    argv element by string replacement; the list is **never** concatenated into a single
    string. The returned argv MUST be executed ``shell=False`` (SEC-DR-1) — that, plus
    the charset validation in :func:`validate_entity_parts`, is what keeps a
    contract-supplied argv safe.
    """
    mapping = {"entity": entity, "slug": slug, "entity_type": entity_type}
    out: list[str] = []
    for token in command:
        for key, value in mapping.items():
            token = token.replace("{" + key + "}", value)
        out.append(token)
    return out


def compute_macro_next(
    project_root: os.PathLike | str,
    log_dir: os.PathLike | str,
    entity: str,
    next_phase_name: str,
) -> str | None:
    """Return the first un-done step of :data:`MACRO_CHAIN` for ``next_phase_name``.

    Reads the entity's events **fresh** each call (resume-correct after an interrupted
    macro): a macro sub-event for step ``s`` is recorded with a ``<next_phase>/<s>``
    marker (its ``to`` field). The recorded-step set is collected, then the first step in
    :data:`MACRO_CHAIN` with no recorded sub-event is returned, or ``None`` when every
    step is present. Read-only — never dispatches the sub-step.
    """
    slug = entity.split(":", 1)[1] if ":" in entity else entity
    log_path = os.path.join(log_dir, f"{slug}.jsonl")
    events, _ = iter_events(project_root, log_path, entity)

    prefix = f"{next_phase_name}/"
    recorded = {
        event["to"][len(prefix):]
        for event in events
        if isinstance(event.get("to"), str) and event["to"].startswith(prefix)
    }
    for step in MACRO_CHAIN:
        if step not in recorded:
            return step
    return None


# ---------------------------------------------------------------------------
# CLI: tagged-union emission with the 0/2/3 exit-code map.
# ---------------------------------------------------------------------------


def run(args: argparse.Namespace) -> int:
    """Execute one ``next_action`` invocation. Returns the process exit code.

    Read-only: never writes the lifecycle log. Emits exactly one tagged-union JSON
    object on stdout for a determinable result (``ready`` / ``terminal`` / ``unresolved``)
    and nothing on stdout for a named fail-fast (which raises and is mapped by
    :func:`main`).
    """
    entity = args.entity
    if ":" not in entity:
        raise LifecycleError(
            UNKNOWN_ENTITY_TYPE, bound_echo(entity) + " (expected <entity_type>:<slug>)"
        )
    entity_type, slug = entity.split(":", 1)
    validate_entity_parts(entity_type, slug)  # raises INVALID_ENTITY_ID / UNKNOWN_ENTITY_TYPE

    contract = load_contract(args.project_root, args.contract)  # screens path (PathEscape)

    log_path = os.path.join(args.log_dir, f"{slug}.jsonl")
    last = last_transition(args.project_root, log_path, entity)
    current_phase = last["to"] if last is not None else P_UNKNOWN

    np = next_phase(contract, entity_type, current_phase)
    if np is None:
        print(json.dumps({
            "status": "terminal",
            "entity": entity,
            "current_phase": current_phase,
            "next_phase": None,
        }))
        return EXIT_OK

    driver = resolve_driver(contract, entity_type, np)
    if driver is None:
        # Delegation-only (Principle 1): never invent a fallback. Hard-stop, exit 3.
        print(json.dumps({
            "status": "unresolved",
            "entity": entity,
            "current_phase": current_phase,
            "next_phase": np,
        }))
        print(
            f"unresolved driver for ({bound_echo(entity_type)}, {bound_echo(np)})",
            file=sys.stderr,
        )
        return EXIT_UNRESOLVED

    result = {
        "status": "ready",
        "entity": entity,
        "current_phase": current_phase,
        "next_phase": np,
        "driver": driver["name"],          # documented rename of loader {name}
        "driver_kind": driver["kind"],      # documented rename of loader {kind}
        "command": substitute_command(
            driver["command"], entity=entity, slug=slug, entity_type=entity_type
        ),
    }
    if driver["kind"] == "pipeline":
        result["macro_next"] = compute_macro_next(
            args.project_root, args.log_dir, entity, np
        )
    print(json.dumps(result))
    return EXIT_OK


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="next_action",
        description="Resolve an entity's next phase + bound driver (read-only).",
    )
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--log-dir", dest="log_dir", default=DEFAULT_LOG_DIR)
    parser.add_argument("--contract", default=None)
    parser.add_argument("--entity", required=True, help="<entity_type>:<slug>")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse ``argv`` and run ``next_action``. Returns the process exit code."""
    args = _build_parser().parse_args(argv)
    try:
        return run(args)
    except (LifecycleError, PathEscape, ContractError) as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
