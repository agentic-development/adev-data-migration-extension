"""``phase_backlog`` CLI: emit one entity's ordered remaining phase chain.

For a single ``--entity``, returns the ordered phases from the entity's current phase
(exclusive) to the terminal phase (inclusive) and the chain length — the critical-path
length input the ``--optimize`` scheduler will consume. ``P_UNKNOWN`` (no events) yields
the full ordered enum; a terminal entity yields an empty chain.

Read-only; recomputes from disk every call (two calls with no intervening ``stamp`` are
byte-identical). No ``--dry-run`` — it writes nothing.

Exit-code convention (engine-wide): success → 0; named faults (``UNKNOWN_ENTITY_TYPE``,
``INVALID_ENTITY_ID``, ``PATH_ESCAPE``, contract errors) → ``CODE:message`` on stderr +
their exit code (2).

Usage::

    python phase_backlog.py --entity <entity_type>:<slug> \\
        [--project-root .] [--contract contracts/migration-phases.yaml] \\
        [--log-dir .context-index/lifecycle-state]
"""

from __future__ import annotations

import argparse
import json
import sys

import dependency_graph as dg
from backends.errors import BackendError
from lifecycle_errors import LifecycleError
from path_safety import PathEscape
from phase_contract import load_contract
from phase_contract_errors import ContractError

DEFAULT_LOG_DIR = ".context-index/lifecycle-state"


def run(args: argparse.Namespace) -> int:
    """Execute one ``phase_backlog`` invocation. Returns the process exit code.

    Read-only. Emits ``{"entity", "remaining": [...], "length": N}`` on stdout, exit 0.
    Named faults raise and are mapped by :func:`main`.
    """
    contract = load_contract(args.project_root, args.contract)  # screens path (PathEscape)
    backlog = dg.compute_backlog(contract, args.project_root, args.log_dir, args.entity)
    print(json.dumps(backlog))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="phase_backlog",
        description="Emit an entity's ordered remaining phase chain (read-only).",
    )
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--contract", default=None)
    parser.add_argument("--log-dir", dest="log_dir", default=DEFAULT_LOG_DIR)
    parser.add_argument("--entity", required=True, help="<entity_type>:<slug>")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse ``argv`` and run ``phase_backlog``. Returns the process exit code."""
    args = _build_parser().parse_args(argv)
    try:
        return run(args)
    except (LifecycleError, PathEscape, ContractError, BackendError) as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
