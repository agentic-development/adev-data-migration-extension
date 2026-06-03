"""Scratch-board test helper for the adev-native adapter.

Provisions a throwaway project root with an adev ``json`` task backend so adapter
tests exercise a real ``tasks.json`` board WITHOUT ever touching a real project
board. Everything lives under a ``tempfile.mkdtemp`` tree that is removed on exit.

The manifest pins ``tasks.db_path`` to the scratch root so adev's
``resolveStorageRoot`` lands the board inside the tempdir deterministically
(otherwise it would fall back to the surrounding git repo root).
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

# Empty-but-valid v2 board document the JsonAdapter accepts on first read.
_EMPTY_BOARD = {"version": 2, "seq": 0, "epics": [], "issues": []}


@contextmanager
def scratch_board() -> Iterator[str]:
    """Yield the absolute path to a temp project root backed by a json board.

    Writes ``.context-index/manifest.yaml`` (``tasks.backend: json`` plus a
    ``tasks.db_path`` pinned to the scratch root) and an empty
    ``.context-index/tasks/tasks.json``. Removes the whole tree on exit.
    """

    root = tempfile.mkdtemp(prefix="adev-native-scratch-")
    try:
        ctx = Path(root) / ".context-index"
        tasks_dir = ctx / "tasks"
        tasks_dir.mkdir(parents=True, exist_ok=True)

        manifest = (
            "project:\n"
            "  name: scratch\n"
            "tasks:\n"
            "  backend: json\n"
            f"  db_path: {root}\n"
        )
        (ctx / "manifest.yaml").write_text(manifest, encoding="utf-8")
        (tasks_dir / "tasks.json").write_text(
            json.dumps(_EMPTY_BOARD), encoding="utf-8"
        )

        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def adev_root() -> str | None:
    """Return the adev plugin root (for locating the board bridge's lib imports).

    Resolved by NAME via the ``ADEV_ROOT`` env var (set by the ``adev`` shell
    function and by adev skills), never an inlined absolute path. ``None`` when
    unset — tests that need the live board skip in that case.
    """

    return os.environ.get("ADEV_ROOT")
