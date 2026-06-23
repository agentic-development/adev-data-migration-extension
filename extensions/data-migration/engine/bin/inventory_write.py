#!/usr/bin/env python3
"""Executable entrypoint for the inventory write CLI (the spec's named entrypoint).

This is a thin shim: it puts the engine directory on ``sys.path`` and delegates to
``inventory.write_cli.main``. It carries **no logic** — all verb behavior lives in the
importable ``inventory.write_cli`` module so the CLI is testable in-process.

Usage::

    python engine/bin/inventory_write.py set-metadata <id> key=value [--project-root .] ...
    python engine/bin/inventory_write.py add-dep <from> <to> [--project-root .] ...
    python engine/bin/inventory_write.py remove-dep <from> <to> [--project-root .] ...
"""

import sys
from pathlib import Path

# Engine dir (the parent of ``bin/``) is the import root for ``inventory`` / ``backends``.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from inventory.write_cli import main  # noqa: E402  (after sys.path setup)

if __name__ == "__main__":
    raise SystemExit(main())
