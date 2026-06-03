"""Test path wiring for the migrate-orchestrate skill suite.

The skill helper imports the engine's modules (``path_safety`` and, in the
fixture-target test, the backends package + engine CLIs). Those live under
``extensions/data-migration/engine/``. To keep the skill tests runnable both
from the extension root and standalone, prepend the engine directory and the
skill directory to ``sys.path`` here (idempotently). Mirrors the
``migrate-bootstrap`` sibling conftest.
"""

from __future__ import annotations

import sys
from pathlib import Path

# tests/ -> migrate-orchestrate/ -> skills/ -> data-migration/ -> engine/
_ENGINE_DIR = Path(__file__).resolve().parents[3] / "engine"

# tests/ -> migrate-orchestrate/  (holds orchestrate.py; the dir name has a
# hyphen, so it cannot be a Python package — orchestrate is imported as a
# top-level module).
_SKILL_DIR = Path(__file__).resolve().parents[1]

# The tests dir itself, so the ``fixtures`` package (the eval charter config +
# fake drivers) is importable as a top-level package by the fixture-target test.
_TESTS_DIR = Path(__file__).resolve().parent

for _p in (str(_TESTS_DIR), str(_SKILL_DIR), str(_ENGINE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
