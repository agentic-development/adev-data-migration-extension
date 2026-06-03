"""Cross-entity dependency-graph layer over the per-entity engine.

This library is the shared core the three read-only view CLIs
(``phase_ready`` / ``phase_blocked`` / ``phase_backlog``) dispatch from. It:

* reads the entity set + declared upstreams through the ``backends.EntitySource``
  role (never a concrete backend — constitution Principle 3);
* materializes ``depends_on`` edges as ``DependencyEdge{from_: downstream, to: upstream}``
  (the same ``{from, to}`` shape ``backend-status-projection`` consumes);
* runs an entity-count guard (``ENTITY_SET_TOO_LARGE``) *before* any edge build,
  then a DFS cycle check (``DEPENDENCY_CYCLE``, member list bounded to <=10 ids);
* exposes an ordered-phase comparator built on the contract's normalized
  ``phases[].index`` (list order = enum order); and
* computes the three cross-entity views the CLIs print.

Readiness gate (v1 — global): the required upstream phase is the contract's single
``dependencies.default_required_upstream_phase`` applied to every edge. There is no
per-edge override in v1.

Everything here is **read-only** and recomputes from disk on every call
(constitution Principle 2, "Disk + backend are the only truth"); two calls with no
intervening ``stamp`` return identical results. Tolerated faults (dangling upstreams,
``no-driver``) are *counted and surfaced* — never silently dropped (Principle 6);
hard faults (cycle, oversize, unreadable source) fail fast with a named code (exit 2).
"""

from __future__ import annotations

import os
from typing import Iterable, List, Optional

from backends.errors import ENTITY_SOURCE_UNAVAILABLE, BackendError
from backends.roles import EntitySource
from backends.types import DependencyEdge, EntityRecord
from lifecycle_errors import (
    DEPENDENCY_CYCLE,
    ENTITY_SET_TOO_LARGE,
    LifecycleError,
    bound_echo,
)
from lifecycle_log import last_transition
from next_action import next_phase, resolve_driver, validate_entity_parts

P_UNKNOWN = "P_UNKNOWN"

# Default cap on the entity set, checked before graph construction (spec: 10,000).
DEFAULT_ENTITY_CAP = 10_000

# Bound on the cycle-member id list surfaced in a DEPENDENCY_CYCLE message (spec: <=10).
_CYCLE_MEMBER_LIMIT = 10


# ---------------------------------------------------------------------------
# Entity read + guards.
# ---------------------------------------------------------------------------


def load_entities(source: EntitySource) -> List[EntityRecord]:
    """Read the entity registry through the ``EntitySource`` role.

    Any failure reaching the source is wrapped as
    ``BackendError(ENTITY_SOURCE_UNAVAILABLE, ...)`` (exit 2) — fail fast, symmetric
    with the projection side's ``STATUS_SINK_UNAVAILABLE``. The raw exception text is
    never echoed verbatim (Principles 4/6); only a bounded marker locates the failure.
    """
    try:
        return list(source.list_entities())
    except Exception as exc:  # noqa: BLE001 — any source failure maps to one named code
        raise BackendError(
            ENTITY_SOURCE_UNAVAILABLE, bound_echo(type(exc).__name__)
        ) from exc


def check_entity_cap(entities: List[EntityRecord], cap: int = DEFAULT_ENTITY_CAP) -> None:
    """Raise ``ENTITY_SET_TOO_LARGE`` (exit 2) when ``len(entities) > cap``.

    Called *before* :func:`derive_edges` so an oversized set never reaches graph
    construction. A no-op at or below the cap.
    """
    if len(entities) > cap:
        raise LifecycleError(ENTITY_SET_TOO_LARGE, str(len(entities)))


# ---------------------------------------------------------------------------
# Edge derivation.
# ---------------------------------------------------------------------------


def derive_edges(entities: Iterable[EntityRecord]) -> List[DependencyEdge]:
    """Materialize ``{from: downstream, to: upstream}`` edges, deduped by ``(from_, to)``.

    One edge per declared upstream; order-preserving on first sight so the output is
    deterministic for idempotent reads.
    """
    seen: set[DependencyEdge] = set()
    out: List[DependencyEdge] = []
    for ent in entities:
        for up in ent.upstreams:
            edge = DependencyEdge(from_=ent.id, to=up)
            if edge not in seen:
                seen.add(edge)
                out.append(edge)
    return out


# ---------------------------------------------------------------------------
# Cycle detection (iterative DFS with a recursion-stack set).
# ---------------------------------------------------------------------------


def _bound_members(members: List[str]) -> str:
    """Render a cycle's member ids bounded to <=10, with a ``+N more`` suffix."""
    if len(members) <= _CYCLE_MEMBER_LIMIT:
        return ",".join(members)
    head = members[:_CYCLE_MEMBER_LIMIT]
    extra = len(members) - _CYCLE_MEMBER_LIMIT
    return ",".join(head) + f",+{extra} more"


def detect_cycle(edges: Iterable[DependencyEdge]) -> None:
    """Raise ``DEPENDENCY_CYCLE`` (exit 2) when the depends_on graph has a directed cycle.

    Edges point downstream→upstream; a cycle in that relation is a self-dependency the
    frontier could never satisfy. Uses an iterative DFS with an explicit recursion-stack
    set (no Python recursion-depth ceiling, so a large graph cannot blow the stack — the
    "not an infinite loop" criterion). On a back-edge, the cycle members are collected,
    sorted for determinism, and bounded to <=10 ids with a ``+N more`` suffix.
    """
    adjacency: dict[str, list[str]] = {}
    for edge in edges:
        adjacency.setdefault(edge.from_, []).append(edge.to)
        adjacency.setdefault(edge.to, [])

    WHITE, GREY, BLACK = 0, 1, 2
    color: dict[str, int] = {node: WHITE for node in adjacency}

    for root in adjacency:
        if color[root] != WHITE:
            continue
        # Stack frames carry (node, iterator-over-neighbours). path mirrors the GREY set
        # for member reconstruction on a back-edge.
        stack: list[tuple[str, "object"]] = [(root, iter(adjacency[root]))]
        path: list[str] = [root]
        color[root] = GREY
        while stack:
            node, it = stack[-1]
            advanced = False
            for nbr in it:
                if color[nbr] == GREY:
                    # Back-edge: the cycle is the path tail from nbr to node, + nbr.
                    idx = path.index(nbr)
                    members = sorted(set(path[idx:]))
                    raise LifecycleError(DEPENDENCY_CYCLE, _bound_members(members))
                if color[nbr] == WHITE:
                    color[nbr] = GREY
                    path.append(nbr)
                    stack.append((nbr, iter(adjacency[nbr])))
                    advanced = True
                    break
            if not advanced:
                color[node] = BLACK
                stack.pop()
                if path and path[-1] == node:
                    path.pop()


# ---------------------------------------------------------------------------
# Ordered-phase comparator.
# ---------------------------------------------------------------------------


def phase_index(contract: dict, entity_type: str, phase: str) -> Optional[int]:
    """Return the zero-based enum index of ``phase`` in ``entity_type``.

    ``P_UNKNOWN`` (no events) → ``-1`` (before every real phase). A phase name not in
    the type's enum → ``None`` (unknown membership). An unknown ``entity_type`` → ``None``.
    """
    if phase == P_UNKNOWN:
        return -1
    body = contract.get("entity_types", {}).get(entity_type)
    if not body:
        return None
    for ph in body["phases"]:
        if ph["name"] == phase:
            return ph["index"]
    return None


def phase_reached_at_least(
    contract: dict, entity_type: str, current: str, required: str
) -> bool:
    """True iff ``index(current) >= index(required)`` in ``entity_type``'s ordered enum.

    ``current == P_UNKNOWN`` (index -1) never reaches a real gate. An unknown ``required``
    for the type (index ``None``) is treated as not-reached — the loader already validates
    the *global* gate phase exists, so this only fires for a per-type membership miss.
    """
    cur = phase_index(contract, entity_type, current)
    req = phase_index(contract, entity_type, required)
    if cur is None or req is None:
        return False
    return cur >= req


# ---------------------------------------------------------------------------
# Per-entity helpers shared by the three views.
# ---------------------------------------------------------------------------


def _entity_type_of(entity_id: str) -> str:
    return entity_id.split(":", 1)[0] if ":" in entity_id else entity_id


def _slug_of(entity_id: str) -> str:
    return entity_id.split(":", 1)[1] if ":" in entity_id else entity_id


def current_phase(project_root, log_dir, entity_id: str) -> str:
    """Read an entity's current phase from disk (the ``to`` of its last transition).

    ``P_UNKNOWN`` when the entity has no events. Read-only; mirrors ``get_phase``.
    """
    log_path = os.path.join(log_dir, f"{_slug_of(entity_id)}.jsonl")
    last = last_transition(project_root, log_path, entity_id)
    return last["to"] if last is not None else P_UNKNOWN


def remaining_phases(contract: dict, entity_type: str, current: str) -> List[str]:
    """Ordered phases from ``current`` (exclusive) to the terminal phase (inclusive).

    ``current == P_UNKNOWN`` → the full ordered enum. A terminal entity → ``[]``.
    """
    body = contract.get("entity_types", {}).get(entity_type)
    if not body:
        return []
    names = [ph["name"] for ph in body["phases"]]
    if current == P_UNKNOWN:
        return list(names)
    if current in names:
        idx = names.index(current)
        return names[idx + 1:]
    # Stale read (current not a member): no fabricated successor.
    return []


def _classify_entity(contract, project_root, log_dir, entity, entity_index, gate_phase):
    """Resolve one entity into a tagged status used by the view computations.

    Returns one of:
      ("terminal", entity_id, None)
      ("unresolved", entity_id, next_phase)
      ("dangling", entity_id, [missing_upstream_ids])
      ("upstream_not_ready", (entity_id, next_phase), [blocking_upstream_ids])
      ("ready", (entity_id, next_phase), None)

    Precedence for a not-ready entity is dangling-upstream > no-driver >
    upstream-not-ready (spec), applied by the caller's branch order here.
    """
    entity_id = entity.id
    et = _entity_type_of(entity_id)
    slug = _slug_of(entity_id)
    # Charset/length validation before any further use (SEC-DR-1 parity).
    validate_entity_parts(et, slug)

    cur = current_phase(project_root, log_dir, entity_id)
    np = next_phase(contract, et, cur)
    if np is None:
        return ("terminal", entity_id, None)

    # Dangling-upstream takes top precedence: a declared upstream with no registry entry
    # (or a malformed id) is surfaced, never dropped (Principle 6).
    missing: List[str] = []
    for up in entity.upstreams:
        if up not in entity_index:
            # Sanitize/bound the missing id for output (printable, <=128 chars).
            missing.append(bound_echo(up))
    if missing:
        return ("dangling", entity_id, missing)

    # No-driver: next_action would exit 3. We detect it here (no subprocess) by an
    # absent (entity_type, next_phase) driver binding — caught, never propagated.
    if resolve_driver(contract, et, np) is None:
        return ("unresolved", entity_id, np)

    # Upstream-not-ready: any upstream below the global gate phase.
    blocking: List[str] = []
    for up in entity.upstreams:
        up_type = _entity_type_of(up)
        up_cur = current_phase(project_root, log_dir, up)
        if not phase_reached_at_least(contract, up_type, up_cur, gate_phase):
            blocking.append(up)
    if blocking:
        return ("upstream_not_ready", (entity_id, np), blocking)

    return ("ready", (entity_id, np), None)


# ---------------------------------------------------------------------------
# View computations (the CLIs stay thin; the logic is unit-tested via the CLIs).
# ---------------------------------------------------------------------------


def _prepare(source) -> tuple[List[EntityRecord], dict]:
    """Read entities, run guards, build + cycle-check edges. Returns (entities, index).

    Fail-fast order: ENTITY_SET_TOO_LARGE (before edges) → DEPENDENCY_CYCLE.
    """
    entities = load_entities(source)
    check_entity_cap(entities)
    edges = derive_edges(entities)
    detect_cycle(edges)
    index = {ent.id: ent for ent in entities}
    return entities, index


def compute_ready(contract, source, project_root, log_dir, gate_phase) -> List[dict]:
    """The dispatchable frontier: ``[{entity, next_phase}, ...]`` sorted deterministically.

    An entity is included iff its ``next_action`` is ``ready`` (a driver is bound), it is
    not terminal, it has no dangling upstream, and every upstream has reached ``gate_phase``.
    """
    entities, index = _prepare(source)
    frontier: List[dict] = []
    for ent in entities:
        kind, payload, _detail = _classify_entity(
            contract, project_root, log_dir, ent, index, gate_phase
        )
        if kind == "ready":
            entity_id, np = payload
            frontier.append({"entity": entity_id, "next_phase": np})
    frontier.sort(key=lambda row: (row["entity"], row["next_phase"]))
    return frontier


def compute_blocked(contract, source, project_root, log_dir, gate_phase) -> dict:
    """Partition not-ready next-phase entities into counted reason sets.

    Returns ``{dangling_upstreams, no_driver, upstream_not_ready, counts}``. Each list is
    sorted deterministically. Terminal and ready entities are excluded (distinct classes).
    Precedence dangling-upstream > no-driver > upstream-not-ready is enforced per entity by
    :func:`_classify_entity`'s branch order, so each entity lands in exactly one list.
    """
    entities, index = _prepare(source)
    dangling: List[dict] = []
    no_driver: List[dict] = []
    upstream_not_ready: List[dict] = []
    for ent in entities:
        kind, payload, detail = _classify_entity(
            contract, project_root, log_dir, ent, index, gate_phase
        )
        if kind == "dangling":
            dangling.append({"entity": payload, "missing_upstreams": sorted(detail)})
        elif kind == "unresolved":
            no_driver.append({"entity": payload, "next_phase": detail})
        elif kind == "upstream_not_ready":
            entity_id, np = payload
            upstream_not_ready.append(
                {"entity": entity_id, "next_phase": np, "blocking_upstreams": sorted(detail)}
            )
    dangling.sort(key=lambda r: r["entity"])
    no_driver.sort(key=lambda r: r["entity"])
    upstream_not_ready.sort(key=lambda r: r["entity"])
    return {
        "dangling_upstreams": dangling,
        "no_driver": no_driver,
        "upstream_not_ready": upstream_not_ready,
        "counts": {
            "dangling_upstreams": len(dangling),
            "no_driver": len(no_driver),
            "upstream_not_ready": len(upstream_not_ready),
        },
    }


def compute_backlog(contract, project_root, log_dir, entity_id: str) -> dict:
    """One entity's remaining phase chain: ``{entity, remaining, length}``.

    ``remaining`` is the ordered phases from current (exclusive) to terminal (inclusive);
    ``length == len(remaining)``. A terminal entity → ``remaining: []``.
    """
    et = _entity_type_of(entity_id)
    slug = _slug_of(entity_id)
    validate_entity_parts(et, slug)
    cur = current_phase(project_root, log_dir, entity_id)
    remaining = remaining_phases(contract, et, cur)
    return {"entity": entity_id, "remaining": remaining, "length": len(remaining)}
