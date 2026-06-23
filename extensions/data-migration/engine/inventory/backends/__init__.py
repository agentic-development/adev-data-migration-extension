"""Pluggable graph-backend sub-package.

Exposes the abstract :class:`GraphBackend` interface and the ``BACKEND_UNSUPPORTED``
named error code. The concrete backends and the availability-based ``select_backend``
factory are re-exported once they land (Tasks 3-4). The rustworkx backend is imported
lazily by the factory so this package imports cleanly when rustworkx is absent.
"""

from __future__ import annotations

from ..errors import BACKEND_UNSUPPORTED
from .base import GraphBackend

__all__ = [
    "GraphBackend",
    "BACKEND_UNSUPPORTED",
]
