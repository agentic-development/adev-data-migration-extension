"""``probe_phase`` CLI: the read-only source-of-truth probe runner.

Runs a phase's declared ``probe`` to test whether the phase has been *reached*, without
advancing or writing anything (constitution "Probe before dispatch … never run a phase
whose source-of-truth probe already holds"). The probe command is executed with
``shell=False`` (driver-resolution SEC-DR-1) — the argv is passed as a list so a
credential-shaped or metacharacter-bearing token can never reach a shell.

Exit-code convention (engine-wide):
  * reached        → 0
  * not-reached    → 1
  * named error    → 2 (``UNKNOWN_PHASE`` / ``UNKNOWN_ENTITY_TYPE`` / ``PROBE_EXEC_ERROR`` / ``PATH_ESCAPE``)
  * not-probeable  → 3 (``probe.kind: none`` or no probe — undeterminable, never conflated with not-reached)

Token substitution: ``{entity}`` / ``{slug}`` / ``{entity_type}`` are substituted
positionally into each ``probe.command`` argv element.

Usage::

    python probe_phase.py --entity <entity_type>:<slug> --phase <PHASE> \\
        [--project-root .] [--contract contracts/migration-phases.yaml] \\
        [--probe-timeout 30]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

from lifecycle_errors import (
    PROBE_EXEC_ERROR,
    UNKNOWN_ENTITY_TYPE,
    UNKNOWN_PHASE,
    LifecycleError,
    bound_echo,
)
from path_safety import PathEscape
from phase_contract import load_contract
from phase_contract_errors import ContractError

DEFAULT_PROBE_TIMEOUT = 30  # seconds (overridable via --probe-timeout)

# Exit codes (engine-wide convention).
EXIT_REACHED = 0
EXIT_NOT_REACHED = 1
EXIT_NOT_PROBEABLE = 3


def _find_phase(contract: dict, entity_type: str, phase_name: str) -> dict:
    if entity_type not in contract["entity_types"]:
        raise LifecycleError(UNKNOWN_ENTITY_TYPE, bound_echo(entity_type))
    for phase in contract["entity_types"][entity_type]["phases"]:
        if phase["name"] == phase_name:
            return phase
    raise LifecycleError(
        UNKNOWN_PHASE, f"{bound_echo(entity_type)}:{bound_echo(phase_name)}"
    )


def _substitute(command: list[str], entity: str, slug: str, entity_type: str) -> list[str]:
    """Positionally substitute the orchestrator tokens into each argv element."""
    mapping = {"entity": entity, "slug": slug, "entity_type": entity_type}
    out: list[str] = []
    for token in command:
        for key, value in mapping.items():
            token = token.replace("{" + key + "}", value)
        out.append(token)
    return out


def _reached_from_result(reached_when: str, result: subprocess.CompletedProcess) -> bool:
    if reached_when == "exit_zero":
        return result.returncode == 0
    if reached_when == "stdout_json_true":
        try:
            parsed = json.loads(result.stdout.decode("utf-8").strip() or "null")
        except (json.JSONDecodeError, ValueError, UnicodeDecodeError):
            return False
        return parsed is True or (isinstance(parsed, dict) and parsed.get("reached") is True)
    # Defensive: an unrecognized reached_when is treated as not-reached. (The contract
    # validator already constrains reached_when, so this should be unreachable.)
    return False


def run(args: argparse.Namespace) -> int:
    """Execute one ``probe_phase`` invocation. Returns the process exit code.

    Read-only: never writes the lifecycle log.
    """
    entity = args.entity
    if ":" not in entity:
        raise LifecycleError(
            UNKNOWN_ENTITY_TYPE, bound_echo(entity) + " (expected <entity_type>:<slug>)"
        )
    entity_type, slug = entity.split(":", 1)

    contract = load_contract(args.project_root, args.contract)  # screens path (PathEscape)
    phase = _find_phase(contract, entity_type, args.phase)

    probe = phase.get("probe")
    if not isinstance(probe, dict) or probe.get("kind") in (None, "none"):
        # Undeterminable — distinct from not-reached so a caller can tell a missing
        # probe from a genuine not-reached.
        print(json.dumps({
            "entity": entity, "phase": args.phase, "reached": None, "status": "not-probeable",
        }))
        return EXIT_NOT_PROBEABLE

    reached_when = probe.get("reached_when") or "exit_zero"
    command = _substitute(probe["command"], entity, slug, entity_type)

    try:
        result = subprocess.run(
            command,
            shell=False,  # SEC-DR-1: never via a shell
            capture_output=True,
            timeout=args.probe_timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise LifecycleError(
            PROBE_EXEC_ERROR, f"{bound_echo(entity)}:{bound_echo(args.phase)}:timeout"
        ) from exc
    except OSError as exc:
        raise LifecycleError(
            PROBE_EXEC_ERROR, f"{bound_echo(entity)}:{bound_echo(args.phase)}"
        ) from exc

    reached = _reached_from_result(reached_when, result)
    print(json.dumps({
        "entity": entity,
        "phase": args.phase,
        "reached": reached,
        "status": "reached" if reached else "not-reached",
    }))
    return EXIT_REACHED if reached else EXIT_NOT_REACHED


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="probe_phase",
        description="Run a phase's source-of-truth probe (read-only).",
    )
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--contract", default=None)
    parser.add_argument("--entity", required=True, help="<entity_type>:<slug>")
    parser.add_argument("--phase", required=True)
    parser.add_argument(
        "--probe-timeout", dest="probe_timeout", type=float, default=DEFAULT_PROBE_TIMEOUT,
        help="wall-clock timeout in seconds (default 30)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse ``argv`` and run ``probe_phase``. Returns the process exit code."""
    args = _build_parser().parse_args(argv)
    try:
        return run(args)
    except (LifecycleError, PathEscape, ContractError) as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
