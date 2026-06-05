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

# The tests dir itself, plus its ``fixtures`` dir. The fixture modules are
# imported by their unique top-level names (e.g. ``eval_orchestrate_env``) so
# that running every suite in one ``pytest`` invocation does not collide on a
# shared ``fixtures`` package name with the sibling migrate-bootstrap suite.
_TESTS_DIR = Path(__file__).resolve().parent
_FIXTURES_DIR = _TESTS_DIR / "fixtures"

for _p in (str(_FIXTURES_DIR), str(_TESTS_DIR), str(_SKILL_DIR), str(_ENGINE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
