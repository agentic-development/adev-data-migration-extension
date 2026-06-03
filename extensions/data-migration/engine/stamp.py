"""``stamp`` CLI: the single writer of a phase transition.

Validates ``(entity, from, to[, evidence][, blocker_reason])`` against the loaded phase
contract, then atomically appends one ``phase_transition`` event to the entity's
lifecycle log. Membership is checked but **adjacency is not** — phase ordering is the
orchestrator's gate, not this writer's (constitution: single writer per derived state).

Emits a JSON summary on stdout and exits 0 on success. Every failure surfaces a single
named ``CODE:message`` on stderr, exits with the error's exit code (2 for named
fail-fast), and writes nothing.

Usage::

    python stamp.py --entity <entity_type>:<slug> --from <PHASE|P_UNKNOWN> --to <PHASE> \\
        [--project-root .] [--contract contracts/migration-phases.yaml] \\
        [--log-dir .context-index/lifecycle-state] [--evidence '<json>'] \\
        [--blocker-reason <str>]
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from lifecycle_errors import (
    INVALID_EVIDENCE,
    UNKNOWN_ENTITY_TYPE,
    UNKNOWN_PHASE,
    LifecycleError,
    bound_echo,
)
from lifecycle_log import append_transition, validate_evidence
from path_safety import PathEscape, safe_resolve
from phase_contract import load_contract
from phase_contract_errors import ContractError

DEFAULT_LOG_DIR = ".context-index/lifecycle-state"

# The sentinel start state: an entity with no events is at P_UNKNOWN, so a transition
# may always declare `from: P_UNKNOWN` even though it is not a contract-declared phase.
START_SENTINEL = "P_UNKNOWN"


def _phase_names(contract: dict, entity_type: str) -> set[str]:
    body = contract["entity_types"][entity_type]
    return {phase["name"] for phase in body["phases"]}


def run(args: argparse.Namespace) -> int:
    """Execute one ``stamp`` invocation. Returns the process exit code."""
    entity = args.entity
    if ":" not in entity:
        raise LifecycleError(
            UNKNOWN_ENTITY_TYPE, bound_echo(entity) + " (expected <entity_type>:<slug>)"
        )
    entity_type, slug = entity.split(":", 1)

    contract = load_contract(args.project_root, args.contract)

    if entity_type not in contract["entity_types"]:
        raise LifecycleError(UNKNOWN_ENTITY_TYPE, bound_echo(entity_type))

    declared = _phase_names(contract, entity_type)
    if args.to not in declared:
        raise LifecycleError(
            UNKNOWN_PHASE, f"{bound_echo(entity_type)}:{bound_echo(args.to)}"
        )
    # `from` may be the start sentinel or any declared phase (no adjacency check).
    if args.from_ != START_SENTINEL and args.from_ not in declared:
        raise LifecycleError(
            UNKNOWN_PHASE, f"{bound_echo(entity_type)}:{bound_echo(args.from_)}"
        )

    evidence = None
    if args.evidence is not None:
        try:
            evidence = json.loads(args.evidence)
        except (json.JSONDecodeError, ValueError) as exc:
            raise LifecycleError(INVALID_EVIDENCE, "evidence is not valid JSON") from exc
        validate_evidence(evidence)  # raises EVIDENCE_TOO_LARGE / INVALID_EVIDENCE

    # Derive the log path from the slug under --log-dir; safe_resolve screens it.
    log_path = os.path.join(args.log_dir, f"{slug}.jsonl")
    resolved = safe_resolve(args.project_root, log_path)  # raises PathEscape before any write

    # Ensure the (screened) lifecycle-state directory exists before the append. The
    # library stays a pure appender; the writer CLI owns directory provisioning.
    os.makedirs(os.path.dirname(resolved), exist_ok=True)

    event = append_transition(
        args.project_root,
        log_path,
        entity=entity,
        from_=args.from_,
        to=args.to,
        evidence=evidence,
        blocker_reason=args.blocker_reason,
    )

    summary = {
        "ok": True,
        "entity": entity,
        "from": event["from"],
        "to": event["to"],
        "log": log_path,
    }
    print(json.dumps(summary))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stamp", description="Append one phase_transition event (single writer)."
    )
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--contract", default=None)
    parser.add_argument("--log-dir", dest="log_dir", default=DEFAULT_LOG_DIR)
    parser.add_argument("--entity", required=True, help="<entity_type>:<slug>")
    parser.add_argument("--from", dest="from_", required=True)
    parser.add_argument("--to", required=True)
    parser.add_argument("--evidence", default=None, help="JSON object (bounded, printable-only)")
    parser.add_argument("--blocker-reason", dest="blocker_reason", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse ``argv`` and run ``stamp``. Returns the process exit code."""
    args = _build_parser().parse_args(argv)
    try:
        return run(args)
    except (LifecycleError, PathEscape, ContractError) as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
