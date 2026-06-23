"""Pluggable graph-backend sub-package.

Exposes the abstract :class:`GraphBackend` interface, the mandatory
:class:`StdlibBackend`, the availability-based :func:`select_backend` factory, and the
``BACKEND_UNSUPPORTED`` named error code. The rustworkx backend is imported lazily by
the factory so this package imports cleanly when rustworkx is absent.
"""

from __future__ import annotations

from ..errors import BACKEND_UNAVAILABLE, BACKEND_UNSUPPORTED
from .base import GraphBackend
from .factory import select_backend
from .stdlib import StdlibBackend

__all__ = [
    "GraphBackend",
    "StdlibBackend",
    "select_backend",
    "BACKEND_UNSUPPORTED",
    "BACKEND_UNAVAILABLE",
]
