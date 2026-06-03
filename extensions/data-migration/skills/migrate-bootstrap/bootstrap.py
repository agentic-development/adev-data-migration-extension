"""Deterministic orchestration helper for the ``migrate-bootstrap`` skill.

The SKILL.md is delegation-only: it dispatches the project-supplied enumerate
and lineage drivers and the task-backends ``EntityRegistrar`` and never
implements a stage itself (constitution Principle 1). This module carries the
*testable* orchestration logic that the skill's CLI surface relies on so the
behavioral contract is unit-testable independent of the markdown:

  * charter-config resolution (``CONFIG_INCOMPLETE``) + registrar wiring
    (``ENTITY_REGISTRAR_UNAVAILABLE``);
  * enumerate dispatch + subset scoping (``--limit`` / ``--pipelines`` ->
    ``dropped_tail[]``);
  * lineage partial-continue (``lineage_failed[]``) + dangling-upstream
    detection (``dangling_upstreams[]``);
  * inventory/topology record assembly + idempotent register via
    ``EntityRegistrar``;
  * dry-run / graph-only gating and the structured JSON summary.

Enumeration and lineage are always *injected callables* — this module dispatches
them but never enumerates or derives lineage itself. That keeps the helper
backend- and source-agnostic (Principle 3): the skill supplies the project
drivers, tests supply fakes.

Stdlib-only. The single non-stdlib dependency in the wider engine (PyYAML) is
not used here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from backends.factory import resolve_backend
from backends.roles import EntityRegistrar

# Named error codes (constitution Principle 6: fail visibly with one named code;
# the string value equals the identifier so the rendered ``CODE:message`` form is
# stable and greppable, matching the engine ``backends.errors`` convention).
CONFIG_INCOMPLETE = "CONFIG_INCOMPLETE"
NO_ENTITIES = "NO_ENTITIES"
ENTITY_REGISTRAR_UNAVAILABLE = "ENTITY_REGISTRAR_UNAVAILABLE"

# Validation failures map to exit code 2 under the engine-wide 0/1/2/3 convention.
DEFAULT_EXIT_CODE = 2


class BootstrapError(Exception):
    """A named, exit-coded bootstrap failure.

    Renders as ``CODE:message`` so failures are visible and matchable by code
    (never by message text). Mirrors ``backends.errors.BackendError`` but lives
    in the skill layer so the helper stays importable without pulling engine
    error internals into its public surface.
    """

    code = "BOOTSTRAP_ERROR"

    def __init__(self, message: str = "", *, exit_code: int = DEFAULT_EXIT_CODE):
        self.message = message
        self.exit_code = exit_code
        super().__init__(f"{self.code}:{message}")

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.code}:{self.message}"


class ConfigIncomplete(BootstrapError):
    """The charter's bootstrap config is missing a required key.

    Carries ``CONFIG_INCOMPLETE`` (exit 2) and names the first missing key.
    """

    code = CONFIG_INCOMPLETE


class EntityRegistrarUnavailable(BootstrapError):
    """The resolved backend does not provide an ``EntityRegistrar`` role.

    Carries ``ENTITY_REGISTRAR_UNAVAILABLE`` (exit 2).
    """

    code = ENTITY_REGISTRAR_UNAVAILABLE


@dataclass(frozen=True)
class BootstrapConfig:
    """Normalized charter config the bootstrap pipeline consumes.

    ``enumerate_driver`` / ``lineage_driver`` are project-supplied driver
    references (the skill resolves them to callables; this module receives the
    callables directly so it stays source-agnostic). ``backend`` is the
    ``BackendConfig`` mapping passed to ``resolve_backend`` to obtain the
    ``EntityRegistrar``. Credentials inside ``backend`` are referenced by env-var
    NAME only (Principle 4) — this module never inlines a token.
    """

    charter: str
    enumerate_driver: str
    lineage_driver: str
    backend: Mapping[str, Any]


# The charter keys that must be present for a bootstrap run to proceed. Order is
# deterministic so ``CONFIG_INCOMPLETE`` always names the *first* missing key.
_REQUIRED_KEYS = ("charter", "enumerate_driver", "lineage_driver", "backend")


def resolve_config(charter_cfg: Mapping[str, Any]) -> BootstrapConfig:
    """Normalize a charter's raw config mapping into a ``BootstrapConfig``.

    Raises :class:`ConfigIncomplete` (``CONFIG_INCOMPLETE``, exit 2) naming the
    first missing required key. Fail fast, fail visibly.
    """
    if not isinstance(charter_cfg, Mapping):
        raise ConfigIncomplete("config must be a mapping")
    for key in _REQUIRED_KEYS:
        if charter_cfg.get(key) in (None, "", {}):
            raise ConfigIncomplete(f"missing required key: {key}")
    return BootstrapConfig(
        charter=str(charter_cfg["charter"]),
        enumerate_driver=str(charter_cfg["enumerate_driver"]),
        lineage_driver=str(charter_cfg["lineage_driver"]),
        backend=dict(charter_cfg["backend"]),
    )


def resolve_registrar(
    config: BootstrapConfig,
    *,
    _resolve: Callable[[Mapping[str, Any]], Any] = resolve_backend,
) -> EntityRegistrar:
    """Resolve the configured backend to an ``EntityRegistrar``.

    Wraps ``resolve_backend`` and asserts the adapter satisfies the
    ``EntityRegistrar`` Protocol via ``isinstance`` (the Protocol is
    ``runtime_checkable``). A backend with no registrar role fails fast with
    :class:`EntityRegistrarUnavailable` (``ENTITY_REGISTRAR_UNAVAILABLE``,
    exit 2). ``_resolve`` is injectable for tests.
    """
    backend = _resolve(config.backend)
    if not isinstance(backend, EntityRegistrar):
        raise EntityRegistrarUnavailable(
            "backend does not provide an EntityRegistrar role"
        )
    return backend
