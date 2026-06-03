"""Phase-contract core: safe loader + normalizer for ``migration-phases@1``.

This module is the **single entry point every engine CLI loads its contract
through**. It parses ``contracts/migration-phases.yaml`` with a *safe* YAML loader,
normalizes it into an in-memory object (assigning each phase a zero-based ``index``
from list position), validates every structural rule (Task 3), and projects the
``SKILL_BY_PHASE`` map and a JSON ``summary``. Loading is **read-only** and **fails
fast** with a named :class:`ContractError` on any malformed contract.

The ``migration-phases@1`` format (normative source: the Live Spec
``phase-contract-core.spec.md``)::

    schema: migration-phases@1
    entity_types:
      <entity_type_name>:               # ^[a-z][a-z0-9_]*$ (e.g. ingestion_pipeline)
        phases:                         # ORDERED list; list order IS the phase enum
          - name: <PHASE_NAME>          # ^[A-Z][A-Z0-9_]*$, unique within the type
            probe:                      # OPTIONAL source-of-truth check
              kind: cli                 # cli | none
              command: ["<argv>", ...]  # non-empty list of strings
              reached_when: exit_zero   # exit_zero | stdout_json_true
            driver:                     # REQUIRED (entity_type,phase) binding
              name: <driver_name>
              kind: cli                 # cli | specialist | skill | pipeline
              command: ["<argv>", ...]  # non-empty list of strings
    dependencies:                       # OPTIONAL cross-entity readiness gating
      default_required_upstream_phase: <PHASE_NAME>

Normalized shape::

    {schema, entity_types: {<name>: {phases: [{name, index, probe?, driver}]}}, dependencies}

Vendor neutrality (Principle 3): the format carries no source-system, cloud, or
target-framework concept. Token substitution of ``{entity}``/``{slug}``/
``{entity_type}`` into ``command`` argv is the **orchestrator's** concern (SEC-1);
this loader only checks a declared ``command`` is a non-empty list of strings. A
``pipeline`` driver kind is accepted and validated but never expanded here
(expansion belongs to ``migrate-orchestrate``).

Safe loading: parsing uses a PyYAML ``SafeLoader`` subclass that disallows aliases
and anchors (raising ``CONTRACT_TOO_LARGE`` per the spec's alias-expansion clause)
and any custom constructor. PyYAML is the engine's single declared parse dependency
(operator-approved; see ``pyproject.toml``); it is used exclusively via this safe
subclass, never via ``yaml.load``.
"""

from __future__ import annotations

import os
import re
from typing import Any

import yaml

from path_safety import safe_resolve
from phase_contract_errors import (
    CONTRACT_PARSE_ERROR,
    CONTRACT_TOO_LARGE,
    ContractError,
    bound_echo,
)

DEFAULT_CONTRACT_RELPATH = "contracts/migration-phases.yaml"
SCHEMA_VERSION = "migration-phases@1"
DEFAULT_MAX_BYTES = 1 << 20  # 1 MiB

PHASE_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
ENTITY_TYPE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")

DRIVER_KINDS = ("cli", "specialist", "skill", "pipeline")
PROBE_KINDS = ("cli", "none")
PROBE_REACHED_WHEN = ("exit_zero", "stdout_json_true")


class _NoAliasSafeLoader(yaml.SafeLoader):
    """A ``SafeLoader`` that refuses YAML aliases and anchors.

    The base ``SafeLoader`` already blocks custom constructors and arbitrary object
    instantiation. This subclass additionally rejects alias/anchor expansion (a
    billion-laughs / amplification vector) per the spec's ``CONTRACT_TOO_LARGE``
    alias clause.
    """


# PyYAML records anchors and composes aliases during composition. Overriding the
# alias composer makes any ``*anchor`` reference raise before construction.
def _compose_node(self, parent, index):  # noqa: ANN001
    if self.check_event(yaml.events.AliasEvent):
        self.get_event()  # consume the alias event before failing
        raise ContractError(
            CONTRACT_TOO_LARGE, "alias/anchor expansion is not permitted"
        )
    return yaml.SafeLoader.compose_node(self, parent, index)


_NoAliasSafeLoader.compose_node = _compose_node


def _parse_yaml(text: str) -> Any:
    """Safe-parse YAML text, mapping parse/scan errors to ``CONTRACT_PARSE_ERROR``."""
    try:
        return yaml.load(text, Loader=_NoAliasSafeLoader)
    except ContractError:
        raise
    except (yaml.YAMLError,) as exc:
        mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
        if mark is not None:
            loc = f"{mark.line + 1}:{mark.column + 1}"
        else:
            loc = "?:?"
        raise ContractError(CONTRACT_PARSE_ERROR, bound_echo(loc)) from exc


def _normalize(data: Any) -> dict:
    """Project a parsed mapping into the normalized contract shape.

    Assigns each phase a zero-based ``index`` from its list position. Performs no
    structural validation (that is :func:`validate_contract`, Task 3); it only
    shapes whatever was parsed so the validator can inspect a uniform structure.
    """
    if not isinstance(data, dict):
        # An empty / scalar document — leave the schema absent so the validator
        # raises UNSUPPORTED_SCHEMA_VERSION / NO_ENTITY_TYPES deterministically.
        data = {}

    raw_entity_types = data.get("entity_types")
    entity_types: dict[str, Any] = {}
    if isinstance(raw_entity_types, dict):
        for et_name, et_body in raw_entity_types.items():
            body = et_body if isinstance(et_body, dict) else {}
            raw_phases = body.get("phases")
            phases = []
            if isinstance(raw_phases, list):
                for index, phase in enumerate(raw_phases):
                    ph = dict(phase) if isinstance(phase, dict) else {"_raw": phase}
                    if isinstance(phase, dict):
                        ph["index"] = index
                    phases.append(ph)
            entity_types[et_name] = {"phases": phases}
    else:
        # Preserve a non-dict entity_types so the validator can flag it.
        entity_types = raw_entity_types if raw_entity_types is not None else {}

    normalized = {
        "schema": data.get("schema"),
        "entity_types": entity_types,
        "dependencies": data.get("dependencies") or {},
    }
    return normalized


def load_contract(
    project_root: os.PathLike | str,
    contract_path: os.PathLike | str | None = None,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> dict:
    """Load, normalize, and validate a ``migration-phases@1`` contract.

    Resolves ``contract_path`` (default ``contracts/migration-phases.yaml``) through
    the path-safety guard, stat-guards the file size before reading, safe-parses the
    YAML, normalizes it (per-phase ``index``), then validates every structural rule.
    Returns the normalized contract object. Read-only: never writes anything.

    Raises :class:`ContractError` (exit code 2) with a single named code on the first
    failure: ``PATH_ESCAPE``, ``CONTRACT_TOO_LARGE``, ``CONTRACT_PARSE_ERROR``, or any
    structural validation code.
    """
    rel = os.fspath(contract_path) if contract_path is not None else DEFAULT_CONTRACT_RELPATH
    resolved = safe_resolve(project_root, rel)  # raises PathEscape before any read

    # Stat-guard the file size BEFORE reading the body (fail before materialization).
    try:
        size = os.path.getsize(resolved)
    except OSError as exc:
        raise ContractError(CONTRACT_PARSE_ERROR, "0:0") from exc
    if size > max_bytes:
        raise ContractError(CONTRACT_TOO_LARGE, f"{size} bytes > {max_bytes}")

    with open(resolved, "r", encoding="utf-8") as fh:
        text = fh.read()

    data = _parse_yaml(text)
    normalized = _normalize(data)
    validate_contract(normalized)
    return normalized


# ---------------------------------------------------------------------------
# Validation, projection, and summary.
# ---------------------------------------------------------------------------


def _is_nonempty_str_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) > 0
        and all(isinstance(item, str) for item in value)
    )


def validate_contract(normalized: dict) -> None:
    """Enforce every ``migration-phases@1`` structural rule, failing fast.

    Raises :class:`ContractError` (exit code 2) with the spec's exact named code on
    the first violation, in a deterministic order. Echoed locations are bounded and
    printable-only via :func:`bound_echo`; a ``command`` array's contents are never
    echoed — only the entity type and phase name identify a location. Writes nothing.
    """
    schema = normalized.get("schema")
    if schema != SCHEMA_VERSION:
        raise ContractError(
            "UNSUPPORTED_SCHEMA_VERSION", bound_echo(schema if schema else "absent")
        )

    entity_types = normalized.get("entity_types")
    if not isinstance(entity_types, dict) or not entity_types:
        raise ContractError("NO_ENTITY_TYPES")

    all_phase_names: set[str] = set()

    for et_name, et_body in entity_types.items():
        if not isinstance(et_name, str) or not ENTITY_TYPE_NAME_RE.match(et_name):
            raise ContractError("INVALID_ENTITY_TYPE_NAME", bound_echo(et_name))

        phases = (et_body or {}).get("phases")
        if not isinstance(phases, list) or not phases:
            raise ContractError("EMPTY_PHASE_LIST", bound_echo(et_name))

        seen: set[str] = set()
        for phase in phases:
            if not isinstance(phase, dict):
                raise ContractError("INVALID_PHASE_NAME", bound_echo(et_name))
            name = phase.get("name")

            if not isinstance(name, str) or not PHASE_NAME_RE.match(name):
                raise ContractError(
                    "INVALID_PHASE_NAME", f"{bound_echo(et_name)}:{bound_echo(name)}"
                )
            if name in seen:
                raise ContractError(
                    "DUPLICATE_PHASE_NAME", f"{bound_echo(et_name)}:{bound_echo(name)}"
                )
            seen.add(name)
            all_phase_names.add(name)

            # Probe (optional).
            probe = phase.get("probe")
            if probe is not None:
                _validate_probe(et_name, name, probe)

            # Driver (required).
            driver = phase.get("driver")
            if not isinstance(driver, dict):
                raise ContractError(
                    "MISSING_DRIVER", f"{bound_echo(et_name)}:{bound_echo(name)}"
                )
            kind = driver.get("kind")
            if kind not in DRIVER_KINDS:
                raise ContractError(
                    "INVALID_DRIVER_KIND",
                    f"{bound_echo(et_name)}:{bound_echo(name)}:{bound_echo(kind)}",
                )
            if not _is_nonempty_str_list(driver.get("command")):
                raise ContractError(
                    "MISSING_COMMAND",
                    f"{bound_echo(et_name)}:{bound_echo(name)}:driver",
                )

    deps = normalized.get("dependencies") or {}
    gate = deps.get("default_required_upstream_phase") if isinstance(deps, dict) else None
    if gate is not None and gate not in all_phase_names:
        raise ContractError("UNKNOWN_GATE_PHASE", bound_echo(gate))


def _validate_probe(et_name: str, phase_name: str, probe: Any) -> None:
    loc = f"{bound_echo(et_name)}:{bound_echo(phase_name)}"
    if not isinstance(probe, dict):
        raise ContractError("INVALID_PROBE", loc)
    kind = probe.get("kind")
    if kind not in PROBE_KINDS:
        raise ContractError("INVALID_PROBE", loc)
    reached_when = probe.get("reached_when")
    if reached_when is not None and reached_when not in PROBE_REACHED_WHEN:
        raise ContractError("INVALID_PROBE", loc)
    # A declared cli probe command, if present, must be a non-empty string list.
    if kind == "cli":
        command = probe.get("command")
        if command is not None and not _is_nonempty_str_list(command):
            raise ContractError(
                "MISSING_COMMAND", f"{loc}:probe"
            )


def skill_by_phase(normalized: dict) -> dict:
    """Project ``{(entity_type, phase): driver}`` over a validated contract.

    The value is the full normalized driver object ``{name, kind, command}`` — the
    binding ``next_action`` resolves. Assumes the contract has already passed
    :func:`validate_contract` (i.e. came from :func:`load_contract`).
    """
    result: dict[tuple[str, str], dict] = {}
    for et_name, et_body in normalized["entity_types"].items():
        for phase in et_body["phases"]:
            driver = phase["driver"]
            result[(et_name, phase["name"])] = {
                "name": driver.get("name"),
                "kind": driver.get("kind"),
                "command": driver.get("command"),
            }
    return result


def summary(normalized: dict) -> dict:
    """Project the ``validate`` JSON summary for a valid contract.

    Shape: ``{schema, entity_types:[{name, phase_count}], driver_kinds:{<kind>:<count>}, ok}``.
    Never includes ``command`` contents (Principle 4); only entity-type names and
    phase counts appear, all bounded via :func:`bound_echo`.
    """
    entity_types = []
    driver_kinds: dict[str, int] = {}
    for et_name, et_body in normalized["entity_types"].items():
        phases = et_body["phases"]
        entity_types.append(
            {"name": bound_echo(et_name), "phase_count": len(phases)}
        )
        for phase in phases:
            kind = phase["driver"].get("kind")
            driver_kinds[kind] = driver_kinds.get(kind, 0) + 1
    return {
        "schema": bound_echo(normalized.get("schema")),
        "entity_types": entity_types,
        "driver_kinds": driver_kinds,
        "ok": True,
    }
