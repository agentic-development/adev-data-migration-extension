"""``resolve_backend(config)`` — resolve a ``BackendConfig`` to a backend adapter.

The factory maps a backend name to its adapter constructor. ``fake``,
``adev-native``, and ``beads`` all resolve to real adapters. An unrecognized
name fails fast with ``UNKNOWN_BACKEND:<name>`` (exit 2).
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Mapping

try:  # TypedDict lives in typing on 3.11+
    from typing import TypedDict
except ImportError:  # pragma: no cover - 3.11+ guaranteed by the constitution
    from typing_extensions import TypedDict  # type: ignore

from .adev_native import AdevNativeBackend
from .beads import BeadsBackend
from .errors import UNKNOWN_BACKEND, BackendError
from .fake import FakeBackend
from .roles import BackendAdapter


class BackendConfig(TypedDict, total=False):
    """Config selecting an adapter. ``backend`` is required in practice; other
    keys are adapter-specific connection settings (credentials by name only).

    Adapter-specific keys:

    - ``adev-native``: ``project_root`` — the consumer project root whose
      ``.context-index/manifest.yaml`` selects the task backend. The adev lib
      location is resolved by the ``ADEV_ROOT`` env-var NAME, never inlined.
    """

    backend: str
    project_root: str


# Registry: backend name -> adapter constructor. Every recognized backend now
# resolves to a real adapter; an unrecognized name fails fast with
# UNKNOWN_BACKEND (never NotImplementedError).
def _make_adev_native(config: Mapping[str, Any]) -> BackendAdapter:
    """Build an ``AdevNativeBackend`` from config.

    Reads ``project_root`` from the config (the consumer project root whose
    ``.context-index/manifest.yaml`` selects the task backend). The adev lib
    location is resolved by the ``ADEV_ROOT`` env-var NAME inside the adapter —
    credentials/paths by name only, never inlined here.
    """

    project_root = config.get("project_root") if isinstance(config, Mapping) else None
    if not project_root:
        raise BackendError(
            UNKNOWN_BACKEND, "adev-native requires a 'project_root' config key"
        )
    return AdevNativeBackend(project_root=str(project_root))


def _make_beads(config: Mapping[str, Any]) -> BackendAdapter:
    """Build a ``BeadsBackend`` from config.

    ``br`` is an optional external CLI; the adapter defaults to the real
    ``br``-backed invoker. Tests pass an injected fake via the ``invoker`` config
    key. Any beads remote/auth connection settings are referenced by env-var
    NAME only (credentials by name only) — never inlined here.
    """

    invoker = config.get("invoker") if isinstance(config, Mapping) else None
    return BeadsBackend(invoker=invoker)


_REGISTRY: Dict[str, Callable[[Mapping[str, Any]], BackendAdapter]] = {
    "fake": lambda _config: FakeBackend(),
    "adev-native": _make_adev_native,
    "beads": _make_beads,
}


def resolve_backend(config: Mapping[str, Any]) -> BackendAdapter:
    """Return the adapter for ``config["backend"]``.

    Raises ``BackendError(UNKNOWN_BACKEND, <name>)`` (exit 2) for an unrecognized
    or missing backend name.
    """

    name = config.get("backend") if isinstance(config, Mapping) else None
    factory = _REGISTRY.get(name) if name is not None else None
    if factory is None:
        raise BackendError(UNKNOWN_BACKEND, "" if name is None else str(name))
    return factory(config)
