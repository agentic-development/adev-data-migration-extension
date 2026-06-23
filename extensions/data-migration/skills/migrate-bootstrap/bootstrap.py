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

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from backends.factory import resolve_backend
from backends.roles import EdgeResult, EntityRegistrar, RegisterResult
from backends.types import DependencyEdge, EntityRecord, validate_entity_id
from inventory.record import StoreRecord

# Re-exported so the skill's public surface (and tests) reference the edge type
# through ``bootstrap`` without reaching into the engine package directly.
__all__ = [
    "BootstrapConfig",
    "BootstrapError",
    "ConfigIncomplete",
    "EntityRegistrarUnavailable",
    "NoEntities",
    "EntityScope",
    "LineageResult",
    "DependencyEdge",
    "EntityRecord",
    "resolve_config",
    "resolve_registrar",
    "enumerate_candidates",
    "derive_lineage",
    "detect_dangling",
    "write_inventory",
    "register",
    "run_bootstrap",
]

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


class NoEntities(BootstrapError):
    """The enumerate driver returned zero candidates for the charter.

    Carries ``NO_ENTITIES`` (exit 2) and echoes what was searched (the charter).
    """

    code = NO_ENTITIES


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


# --------------------------------------------------------------------------
# Stage 1: enumerate + subset scoping
# --------------------------------------------------------------------------


@dataclass
class EntityScope:
    """The resolved candidate scope produced by the enumerate stage.

    A single object the downstream stages (lineage, inventory, register) all
    consume, so a ``--limit`` / ``--pipelines`` subset scopes *every* stage, not
    just enumeration (spec criterion 2).

    * ``carried`` — the stable-sorted candidate records that proceed.
    * ``dropped_tail`` — ids excluded by ``--limit`` / ``--pipelines``, recorded
      so the exclusion is visible, never silently truncated (Principle 6).
    * ``missing_pipelines`` — requested ``--pipelines`` slugs with no matching
      candidate, surfaced so a typo'd/absent request is not silently ignored.
    """

    carried: List[EntityRecord] = field(default_factory=list)
    dropped_tail: List[str] = field(default_factory=list)
    missing_pipelines: List[str] = field(default_factory=list)


def _slug_of(entity_id: str) -> str:
    """Return the ``slug`` half of a ``<entity_type>:<slug>`` id."""
    return entity_id.split(":", 1)[1]


def enumerate_candidates(
    config: BootstrapConfig,
    enumerate_driver: Callable[[BootstrapConfig], Sequence[EntityRecord]],
    *,
    limit: Optional[int] = None,
    pipelines: Optional[Sequence[str]] = None,
) -> EntityScope:
    """Dispatch the project enumerate driver and resolve the candidate scope.

    Delegation-only: this never enumerates a source itself — it calls the
    injected ``enumerate_driver`` (the skill supplies the project driver; tests
    supply a fake). The returned candidates are validated (``<entity_type>:<slug>``
    grammar), stable-sorted by id, then scoped:

    * ``--pipelines`` keeps candidates whose slug is in the requested set;
      requested slugs with no match are recorded in ``missing_pipelines``.
    * ``--limit N`` keeps the first N (after the pipelines filter); the rest go
      to ``dropped_tail``.

    Raises :class:`NoEntities` (``NO_ENTITIES``, exit 2) echoing the charter when
    the driver returns zero candidates.
    """
    produced = list(enumerate_driver(config))
    if not produced:
        raise NoEntities(f"{config.charter}: enumerate driver returned no entities")

    # Validate every id up front (fail fast on a malformed driver result).
    for rec in produced:
        validate_entity_id(rec.id)

    # Stable-sort by id so the candidate order is deterministic across runs.
    ordered = sorted(produced, key=lambda r: r.id)

    scope = EntityScope()

    # --pipelines: filter to the named slugs; record unmatched requests.
    if pipelines is not None:
        requested = list(pipelines)
        requested_set = set(requested)
        selected = [r for r in ordered if _slug_of(r.id) in requested_set]
        not_selected = [r for r in ordered if _slug_of(r.id) not in requested_set]
        matched_slugs = {_slug_of(r.id) for r in selected}
        scope.missing_pipelines = [s for s in requested if s not in matched_slugs]
        scope.dropped_tail.extend(r.id for r in not_selected)
        ordered = selected

    # --limit N: keep the first N, record the remainder as the dropped tail.
    if limit is not None and limit >= 0 and len(ordered) > limit:
        scope.dropped_tail.extend(r.id for r in ordered[limit:])
        ordered = ordered[:limit]

    scope.carried = ordered
    # Keep the dropped tail in stable id order for deterministic reporting.
    scope.dropped_tail = sorted(scope.dropped_tail)
    return scope


# --------------------------------------------------------------------------
# Stage 2: derive lineage (partial-continue) + dangling detection
# --------------------------------------------------------------------------


@dataclass
class LineageResult:
    """Lineage derived for the carried scope.

    * ``upstreams_by_id`` — per carried entity, its upstream ids (the lineage
      driver's answer). A candidate whose driver call failed is absent here and
      present in ``lineage_failed``.
    * ``edges`` — the deduped ``depends_on`` edge set (``from_`` downstream ->
      ``to`` upstream), in stable order.
    * ``lineage_failed`` — ids whose lineage driver raised; recorded and skipped,
      the run continues (partial-continue, Principle 6).
    """

    upstreams_by_id: dict = field(default_factory=dict)
    edges: List[DependencyEdge] = field(default_factory=list)
    lineage_failed: List[str] = field(default_factory=list)


def derive_lineage(
    scope: EntityScope,
    lineage_driver: Callable[[EntityRecord], Sequence[str]],
) -> LineageResult:
    """Dispatch the project lineage driver per carried candidate.

    Delegation-only: this never derives lineage itself — it calls the injected
    ``lineage_driver`` once per carried entity and only does bookkeeping. A
    driver that raises for one candidate adds that id to ``lineage_failed`` and
    the loop continues with the rest (partial-continue, spec criterion 3). The
    returned ``edges`` are a deduped, stable-ordered ``DependencyEdge`` set
    (``from_`` = downstream candidate, ``to`` = declared upstream).
    """
    result = LineageResult()
    seen_edges: set = set()
    for entity in scope.carried:
        try:
            upstreams = list(lineage_driver(entity))
        except Exception:  # noqa: BLE001 - partial-continue: record and proceed
            result.lineage_failed.append(entity.id)
            continue
        result.upstreams_by_id[entity.id] = upstreams
        for up in upstreams:
            edge = DependencyEdge(from_=entity.id, to=up)
            if edge not in seen_edges:
                seen_edges.add(edge)
                result.edges.append(edge)
    # Stable, deterministic ordering for reporting and registration.
    result.edges.sort(key=lambda e: (e.from_, e.to))
    result.lineage_failed.sort()
    return result


def detect_dangling(
    scope: EntityScope,
    edges: Sequence[DependencyEdge],
) -> List[str]:
    """Return upstream ids referenced by an edge but absent from the carried set.

    A declared upstream with no carried (and thus no registered) entity is a
    *dangling upstream*: it is recorded (counted, listed) and never silently
    dropped, and it never aborts the run (spec criterion 5). The operator
    resolves it by bootstrapping that upstream's charter or widening the subset.
    Returns a sorted, de-duplicated id list.
    """
    carried_ids = {e.id for e in scope.carried}
    dangling = {edge.to for edge in edges if edge.to not in carried_ids}
    return sorted(dangling)


# --------------------------------------------------------------------------
# Stage 3: inventory write + idempotent register
# --------------------------------------------------------------------------


def write_inventory(
    scope: EntityScope,
    lineage: LineageResult,
) -> List[Dict[str, Any]]:
    """Assemble the inventory/topology records for the carried scope as plain data.

    Each record is ``{"id", "entity_type", "upstreams", "metadata"}`` (the
    upstreams come from the lineage result; a candidate with no derived lineage
    gets an empty list). ``metadata`` is a pass-through of the enumerate driver's
    ``EntityRecord.metadata`` (defaulting to ``{}`` when absent — bootstrap
    synthesizes none). Returned in stable id order so the on-disk inventory is
    deterministic. Pure data assembly — no backend writes here (``--graph-only``
    stops after this; spec criterion 7).
    """
    records: List[Dict[str, Any]] = []
    for entity in sorted(scope.carried, key=lambda e: e.id):
        records.append(
            {
                "id": entity.id,
                "entity_type": entity.entity_type,
                "upstreams": list(lineage.upstreams_by_id.get(entity.id, [])),
                "metadata": dict(getattr(entity, "metadata", {}) or {}),
            }
        )
    return records


def register(
    registrar: EntityRegistrar,
    scope: EntityScope,
    lineage: LineageResult,
    *,
    graph_only: bool = False,
) -> Tuple[Optional[RegisterResult], Optional[EdgeResult]]:
    """Register the carried entities and their edges idempotently.

    When ``graph_only`` is set, short-circuits before any registrar call and
    returns ``(None, None)`` — the inventory was written but nothing is
    registered (spec criterion 7). Otherwise registers entities first (with
    their upstreams populated), then edges, via ``EntityRegistrar`` — which dedupes
    by id/edge so a re-run over unchanged inputs creates nothing (spec criterion
    4, idempotency). Returns the ``RegisterResult`` / ``EdgeResult`` so the
    summary can surface ``created`` vs ``unchanged`` counts.
    """
    if graph_only:
        return None, None

    entities = [
        EntityRecord(
            id=entity.id,
            entity_type=entity.entity_type,
            upstreams=list(lineage.upstreams_by_id.get(entity.id, [])),
        )
        for entity in sorted(scope.carried, key=lambda e: e.id)
    ]
    register_result = registrar.register_entities(entities)
    edge_result = registrar.create_edges(lineage.edges)
    return register_result, edge_result


# --------------------------------------------------------------------------
# Stage 4: orchestrate the pipeline + structured JSON summary
# --------------------------------------------------------------------------

# Entity-derived strings echoed in the summary are *untrusted output* (spec
# Postconditions): bound their length and strip control characters so a
# downstream consumer never receives an unbounded or non-printable payload and
# never evaluates it as code/commands.
_SUMMARY_STR_LIMIT = 256


def _sanitize(value: str) -> str:
    """Return a bounded, printable rendering of an entity-derived string.

    Strips control characters (anything below 0x20 plus DEL) and bounds the
    length to ``_SUMMARY_STR_LIMIT``. Used for ``dropped_tail[]`` /
    ``lineage_failed[]`` / ``dangling_upstreams[]`` summary values.
    """
    cleaned = "".join(ch for ch in str(value) if ord(ch) >= 32 and ord(ch) != 127)
    return cleaned.strip()[:_SUMMARY_STR_LIMIT]


def _to_store_records(inventory: Sequence[Dict[str, Any]]) -> List[StoreRecord]:
    """Map assembled inventory dicts to ``StoreRecord``s for the store upsert.

    A straight field mapping (``id``/``entity_type``/``upstreams``/``metadata``);
    ``metadata`` is the enumerate driver's pass-through, defaulting to ``{}``.
    """
    return [
        StoreRecord(
            id=rec["id"],
            entity_type=rec["entity_type"],
            upstreams=list(rec.get("upstreams", [])),
            metadata=dict(rec.get("metadata", {}) or {}),
        )
        for rec in inventory
    ]


def run_bootstrap(
    config: BootstrapConfig,
    *,
    enumerate_driver: Callable[[BootstrapConfig], Sequence[EntityRecord]],
    lineage_driver: Callable[[EntityRecord], Sequence[str]],
    registrar: EntityRegistrar,
    store: Any,
    limit: Optional[int] = None,
    pipelines: Optional[Sequence[str]] = None,
    dry_run: bool = False,
    graph_only: bool = False,
) -> Dict[str, Any]:
    """Run the bootstrap pipeline and return a structured, JSON-serializable summary.

    Wires the stages in order — enumerate -> lineage -> inventory -> store upsert
    -> register — dispatching the injected project drivers, the ``InventoryStore``
    (source of truth), and the ``EntityRegistrar`` (downstream projection); never
    implementing a stage inline. The store upsert always precedes registration
    (constitution Principle 3: the store outranks the backend projection); a store
    write failure (a ``StoreError``) propagates uncaught so bootstrap fails fast
    BEFORE any registration (spec Behaviors). Writes are gated: ``dry_run``
    registers nothing and opens the store in dry-run mode (read-only plan with the
    same summary shape, ``dry_run: true``); ``graph_only`` stops after the store
    upsert (the inventory is the graph) and skips registration.

    ``store`` is a required injected object exposing ``upsert(records)`` (the CLI
    constructs the real ``InventoryStore``; tests pass a fake) — there is no
    silent no-store path.

    The summary keys are: ``charter``, ``registered`` (count), ``edges`` (count),
    ``dropped_tail[]``, ``lineage_failed[]``, ``dangling_upstreams[]``, ``store``
    (a created/updated/unchanged/dangling block), ``dry_run``, ``graph_only``, and
    the exact ``handoff`` command (``/migrate-orchestrate --charter <m>``).
    Entity-derived list values are sanitized (bounded, printable) — untrusted output.
    """
    scope = enumerate_candidates(
        config, enumerate_driver, limit=limit, pipelines=pipelines
    )
    lineage = derive_lineage(scope, lineage_driver)
    inventory = write_inventory(scope, lineage)
    dangling = detect_dangling(scope, lineage.edges)

    # Stage: persist the carried entities into the inventory store (source of
    # truth) BEFORE the backend projection. A StoreError propagates uncaught so
    # registration never runs on a failed store write (Principle 3 + Behaviors).
    store_summary = store.upsert(_to_store_records(inventory))

    # Gate every backend write on dry_run / graph_only. A dry run plans but
    # registers nothing; graph-only stops after the inventory/store write.
    if not dry_run:
        register(registrar, scope, lineage, graph_only=graph_only)

    # Counts reflect what is (or, under dry-run, would be) registered.
    registered_count = len(inventory)
    edge_count = len(lineage.edges)

    return {
        "charter": config.charter,
        "registered": registered_count,
        "edges": edge_count,
        "dropped_tail": [_sanitize(i) for i in scope.dropped_tail],
        "lineage_failed": [_sanitize(i) for i in lineage.lineage_failed],
        "dangling_upstreams": [_sanitize(i) for i in dangling],
        "missing_pipelines": [_sanitize(s) for s in scope.missing_pipelines],
        "store": {
            "created": len(store_summary.get("created", [])),
            "updated": len(store_summary.get("updated", [])),
            "unchanged": len(store_summary.get("unchanged", [])),
            "dangling": store_summary.get("dangling_upstream_count", 0),
        },
        "dry_run": dry_run,
        "graph_only": graph_only,
        "handoff": f"/migrate-orchestrate --charter {config.charter}",
    }
