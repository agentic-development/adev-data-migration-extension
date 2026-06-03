"""``resolve_backend(config)`` — resolve a ``BackendConfig`` to a backend adapter.

The factory maps a backend name to its adapter constructor. ``fake`` is built
here; ``adev-native`` and ``beads`` are recognized registry keys whose adapters
land in sibling specs — resolving them today raises ``NotImplementedError`` (they
are valid names, NOT ``UNKNOWN_BACKEND``). An unrecognized name fails fast with
``UNKNOWN_BACKEND:<name>`` (exit 2).
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Mapping

try:  # TypedDict lives in typing on 3.11+
    from typing import TypedDict
except ImportError:  # pragma: no cover - 3.11+ guaranteed by the constitution
    from typing_extensions import TypedDict  # type: ignore

from .adev_native import AdevNativeBackend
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


def _deferred(name: str) -> Callable[[Mapping[str, Any]], BackendAdapter]:
    def _factory(_config: Mapping[str, Any]) -> BackendAdapter:
        raise NotImplementedError(
            f"backend '{name}' adapter is not implemented yet (lands in a sibling spec)"
        )

    return _factory


# Registry: backend name -> adapter constructor. Recognized names that are not
# yet implemented map to a deferred factory so they resolve as "known but not
# ready", never as UNKNOWN_BACKEND.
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


_REGISTRY: Dict[str, Callable[[Mapping[str, Any]], BackendAdapter]] = {
    "fake": lambda _config: FakeBackend(),
    "adev-native": _make_adev_native,
    "beads": _deferred("beads"),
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
