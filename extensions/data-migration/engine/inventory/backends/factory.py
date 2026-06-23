"""Availability-based graph-backend selection.

``select_backend(graph, *, force=None)`` returns the rustworkx backend when
``import rustworkx`` succeeds, else the mandatory stdlib backend. ``force`` overrides
the auto-selection for tests. A forced-but-unavailable (or unknown) backend raises a
**named** ``StoreError`` with **no silent fallback** (constitution Principle 1:
hard-stop on an unresolved selection) — exit code 2.

``_rustworkx_available`` is isolated so tests can monkeypatch the availability probe
without manipulating the import system.
"""

from __future__ import annotations

import importlib.util

from ..errors import BACKEND_UNAVAILABLE, StoreError
from .base import GraphBackend
from .stdlib import StdlibBackend


def _rustworkx_available() -> bool:
    """True iff ``rustworkx`` is importable. Isolated for test monkeypatching."""
    return importlib.util.find_spec("rustworkx") is not None


def _make_rustworkx(graph) -> GraphBackend:
    """Construct the rustworkx backend, importing it lazily (only when available)."""
    from .rustworkx_backend import RustworkxBackend

    return RustworkxBackend(graph)


def select_backend(graph, *, force: str | None = None) -> GraphBackend:
    """Return the active :class:`GraphBackend` for ``graph``.

    * ``force is None`` — rustworkx if importable, else stdlib.
    * ``force == "stdlib"`` — always the stdlib backend.
    * ``force == "rustworkx"`` — the rustworkx backend, or ``BACKEND_UNAVAILABLE`` when
      rustworkx is not importable (named error, no silent fallback).
    * any other ``force`` — ``BACKEND_UNAVAILABLE`` naming the unknown backend.
    """
    if force is None:
        if _rustworkx_available():
            return _make_rustworkx(graph)
        return StdlibBackend(graph)

    if force == "stdlib":
        return StdlibBackend(graph)

    if force == "rustworkx":
        if _rustworkx_available():
            return _make_rustworkx(graph)
        raise StoreError(BACKEND_UNAVAILABLE, "rustworkx")

    raise StoreError(BACKEND_UNAVAILABLE, force)
