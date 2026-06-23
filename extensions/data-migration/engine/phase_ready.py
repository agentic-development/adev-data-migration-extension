"""``phase_ready`` CLI: emit the cross-entity dispatchable frontier as JSON.

The frontier is exactly the ``(entity, next_phase)`` tuples whose ``next_action`` is
``ready`` (a driver is bound), that are not terminal, have no dangling upstream, and
whose every upstream has reached the contract's global
``dependencies.default_required_upstream_phase`` (the readiness gate).

It is **read-only** and recomputes from disk every call (constitution Principle 2);
two calls with no intervening ``stamp`` produce byte-identical stdout (the frontier is
sorted deterministically). There is no ``--dry-run`` flag — it writes nothing.

Exit-code convention (engine-wide): success → 0. Hard faults (``DEPENDENCY_CYCLE``,
``ENTITY_SET_TOO_LARGE``, ``ENTITY_SOURCE_UNAVAILABLE``, ``PATH_ESCAPE``) fail fast with
``CODE:message`` on stderr and exit 2, emitting **no partial frontier**.

Usage::

    python phase_ready.py [--project-root .] [--contract contracts/migration-phases.yaml] \\
        [--log-dir .context-index/migration-state] [--store-dir inventory]
"""

from __future__ import annotations

import argparse
import json
import sys

import dependency_graph as dg
from backends.errors import BackendError
from inventory.errors import StoreError
from inventory.source import InventoryStoreSource
from lifecycle_errors import LifecycleError
from lifecycle_log import DEFAULT_LOG_DIR
from path_safety import PathEscape
from phase_contract import load_contract
from phase_contract_errors import ContractError


def _resolve_source(args, source):
    """Return the injected ``source`` (tests) or a store-backed source from ``--store-dir``.

    Topology is the inventory store's truth (constitution Principle 3), so the default
    source is an :class:`InventoryStoreSource` reading ``--store-dir`` — never the task
    backend. The injected-source seam is preserved for tests.
    """
    if source is not None:
        return source
    return InventoryStoreSource(args.project_root, args.store_dir)


def run(args: argparse.Namespace, *, source=None) -> int:
    """Execute one ``phase_ready`` invocation. Returns the process exit code.

    Read-only. Emits ``{"frontier": [{entity, next_phase}, ...]}`` on stdout and exits 0.
    Named faults raise and are mapped by :func:`main` (no partial output on a hard fault).
    """
    contract = load_contract(args.project_root, args.contract)  # screens path (PathEscape)
    gate_phase = (contract.get("dependencies") or {}).get("default_required_upstream_phase")
    src = _resolve_source(args, source)
    frontier = dg.compute_ready(
        contract, src, args.project_root, args.log_dir, gate_phase
    )
    print(json.dumps({"frontier": frontier}))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="phase_ready",
        description="Emit the cross-entity dispatchable frontier (read-only).",
    )
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--contract", default=None)
    parser.add_argument("--log-dir", dest="log_dir", default=DEFAULT_LOG_DIR)
    parser.add_argument("--store-dir", dest="store_dir", default="inventory")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse ``argv`` and run ``phase_ready``. Returns the process exit code."""
    args = _build_parser().parse_args(argv)
    try:
        return run(args)
    except (LifecycleError, PathEscape, ContractError, BackendError, StoreError) as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
