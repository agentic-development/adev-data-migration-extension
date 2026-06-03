"""Test path wiring for the migrate-bootstrap skill suite.

The skill helper imports the engine's ``backends`` package (``EntityRegistrar``,
``EntityRecord``, ``DependencyEdge``, ``resolve_backend``, ``FakeBackend``). That
package lives under ``extensions/data-migration/engine/``. To keep the skill
tests runnable both from the extension root and standalone, prepend the engine
directory to ``sys.path`` here (idempotently).
"""

from __future__ import annotations

import sys
from pathlib import Path

# tests/ -> migrate-bootstrap/ -> skills/ -> data-migration/ -> engine/
_ENGINE_DIR = Path(__file__).resolve().parents[3] / "engine"

# tests/ -> migrate-bootstrap/  (holds bootstrap.py; the dir name has a hyphen,
# so it cannot be a Python package — bootstrap is imported as a top-level module).
_SKILL_DIR = Path(__file__).resolve().parents[1]

# The tests dir itself, so the ``fixtures`` package (holding the eval charter
# config + fake drivers) is importable as a top-level package by the
# fixture-target acceptance test.
_TESTS_DIR = Path(__file__).resolve().parent

for _p in (str(_TESTS_DIR), str(_SKILL_DIR), str(_ENGINE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
