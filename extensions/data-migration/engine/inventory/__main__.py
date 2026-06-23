"""``inventory`` CLI shim: ``import`` / ``flush`` / ``read`` the inventory store.

Mirrors the engine-wide CLI shape (``phase_ready.py``): argparse subcommands,
``--project-root`` / ``--store-dir`` / ``--dry-run`` flags, a structured JSON summary
on stdout, and a ``main()`` that maps named errors to the uniform exit-code space
(``0`` success/no-op, ``2`` fail-fast). On a fault, ``CODE:message`` is printed to
stderr and **no partial summary** is emitted to stdout.

Usage::

    python -m inventory import --project-root . --store-dir inventory [--dry-run]
    python -m inventory flush  --project-root . --store-dir inventory [--dry-run]
    python -m inventory read   --project-root . --store-dir inventory
"""

from __future__ import annotations

import argparse
import json
import sys

from path_safety import PathEscape

from .errors import StoreError
from .store import InventoryStore


def run(args: argparse.Namespace) -> int:
    """Execute one CLI invocation. Returns the process exit code (0 on success).

    Builds an :class:`InventoryStore`, performs the requested verb, and prints the
    JSON summary on stdout. Named faults raise and are mapped by :func:`main`.
    """
    store = InventoryStore(
        project_root=args.project_root,
        store_dir=args.store_dir,
        dry_run=args.dry_run,
    )
    if args.command == "import":
        summary = store.import_jsonl()
    elif args.command == "flush":
        summary = store.flush()
    elif args.command == "read":
        records = store.read()
        summary = {
            "operation": "read",
            "entity_count": len(records),
            "entities": [
                {
                    "id": r.id,
                    "entity_type": r.entity_type,
                    "upstreams": r.upstreams,
                    "metadata": r.metadata,
                }
                for r in records
            ],
        }
    else:  # pragma: no cover - argparse restricts choices
        raise StoreError("UNKNOWN_COMMAND", args.command)

    print(json.dumps(summary, sort_keys=True))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="inventory",
        description="Sync the inventory store (JSONL truth <-> derived SQLite index).",
    )
    parser.add_argument("command", choices=["import", "flush", "read"])
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--store-dir", dest="store_dir", default="inventory")
    parser.add_argument("--dry-run", dest="dry_run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse ``argv`` and run the verb. Returns the process exit code."""
    args = _build_parser().parse_args(argv)
    try:
        return run(args)
    except (StoreError, PathEscape) as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


__all__ = ["main", "run"]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
