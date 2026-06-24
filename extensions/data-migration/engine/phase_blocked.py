"""``phase_blocked`` CLI: emit the not-ready entities grouped by classified reason.

For each entity with a non-terminal next phase that is *not* dispatchable, the reason is
classified into one of three counted, listed sets, by precedence
``dangling-upstream > no-driver > upstream-not-ready``:

* ``dangling_upstreams`` — a declared upstream has no registry entry (or a bad id); the
  missing id is surfaced bounded to <=128 chars, never silently dropped (Principle 6).
* ``no_driver`` — ``next_action`` would resolve ``unresolved`` (exit 3); the per-entity
  exit-3 is **caught** and does NOT set the process exit code (delegation-only: surfaced,
  never fabricated).
* ``upstream_not_ready`` — an upstream has not reached the global gate phase; the blocking
  upstream(s) are named.

Terminal entities are a distinct partition class — excluded entirely (not a blocked
reason). The CLI exits **0** even with blocked entries (the query succeeded; the counts
make every tolerated fault visible per the charter "tolerated faults are counted and
surfaced" invariant). Hard faults (``DEPENDENCY_CYCLE``, ``ENTITY_SET_TOO_LARGE``,
``ENTITY_SOURCE_UNAVAILABLE``, ``PATH_ESCAPE``) fail fast exit 2 with no partial output.

Read-only; recomputes from disk every call. No ``--dry-run`` (writes nothing).

Usage::

    python phase_blocked.py [--project-root .] [--contract contracts/migration-phases.yaml] \\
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

    Topology comes from the inventory store (Principle 3), so the default source is an
    :class:`InventoryStoreSource` reading ``--store-dir`` — never the task backend.
    """
    if source is not None:
        return source
    return InventoryStoreSource(args.project_root, args.store_dir)


def run(args: argparse.Namespace, *, source=None) -> int:
    """Execute one ``phase_blocked`` invocation. Returns the process exit code.

    Read-only. Emits the grouped counted reason sets on stdout and exits 0 (even with
    blocked entries). Named hard faults raise and are mapped by :func:`main`.
    """
    contract = load_contract(args.project_root, args.contract)  # screens path (PathEscape)
    gate_phase = (contract.get("dependencies") or {}).get("default_required_upstream_phase")
    src = _resolve_source(args, source)
    blocked = dg.compute_blocked(
        contract, src, args.project_root, args.log_dir, gate_phase
    )
    print(json.dumps(blocked))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="phase_blocked",
        description="Emit not-ready entities grouped by classified reason (read-only).",
    )
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--contract", default=None)
    parser.add_argument("--log-dir", dest="log_dir", default=DEFAULT_LOG_DIR)
    parser.add_argument("--store-dir", dest="store_dir", default="inventory")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse ``argv`` and run ``phase_blocked``. Returns the process exit code."""
    args = _build_parser().parse_args(argv)
    try:
        return run(args)
    except (LifecycleError, PathEscape, ContractError, BackendError, StoreError) as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
