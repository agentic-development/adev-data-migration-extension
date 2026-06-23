"""``inventory_query`` CLI: the multi-verb read surface over the inventory graph.

A thin, **read-only** view of disk truth (constitution Principle 2): every invocation
rebuilds an :class:`InventoryStore` (whose ``read()`` runs an import-if-stale freshness
check), constructs an :class:`InventoryGraph` from it, selects a ``GraphBackend``
(rustworkx if importable, else stdlib), and emits a structured JSON result on stdout.
Two calls with no intervening write produce identical output.

Verbs: ``ready``, ``deps``, ``upstream``, ``downstream``, ``blockers``, ``requires``,
``show``, ``metrics``, ``lineage``. Verb semantics are deliberately distinct:

* ``upstream``/``downstream`` — **direct** (one-hop) neighbours (``backend.upstream`` /
  ``backend.downstream``);
* ``requires`` — the **transitive upstream closure** (``backend.ancestors``);
* ``deps`` — the entity's **declared** dependency edges (from its ``StoreRecord``);
* ``blockers`` — the subset of direct upstreams not themselves topologically ready;
* ``ready`` — entities whose every upstream is resolved (**topological**, never
  phase-gated — ``backend.ready``);
* ``metrics`` — the pinned ``{node_count, edge_count, ready_count, blocked_count}``;
* ``lineage`` — a backend-neutral graph export (``--format dot|json``, all ids escaped).

``--attr key=value`` (repeatable, AND) filters the candidate id set by metadata
equality; the key is validated to ``[a-zA-Z0-9_-]+`` and key/value are bound as SQLite
parameters (never string-concatenated). Vendor-neutral: no project-specific flags.

Exit-code convention (engine-wide, restricted for reads): ``0`` on success/no-op
(including an empty result), ``2`` on a fail-fast fault (``ENTITY_NOT_FOUND``,
``PATH_ESCAPE``, ``DEPENDENCY_CYCLE``, a malformed ``--attr`` token, or argparse's own
usage error). The engine's ``1``/``3`` codes never arise for reads. On a fault,
``CODE:message`` is printed to stderr and **no partial result** is emitted to stdout.

Usage::

    python -m inventory.query_cli <verb> [id] [--project-root .] [--store-dir inventory]
        [--attr key=value ...] [--format dot|json] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from path_safety import PathEscape

from lifecycle_errors import LifecycleError

from .backends.factory import select_backend
from .errors import ENTITY_NOT_FOUND, StoreError
from .graph import InventoryGraph
from .store import InventoryStore

# Verbs that take a positional ``id`` argument.
_ID_VERBS = ("deps", "upstream", "downstream", "blockers", "requires", "show")
# Verbs that operate over the whole graph (no positional id).
_SET_VERBS = ("ready", "metrics", "lineage")
_ALL_VERBS = (*_ID_VERBS, "ready", "metrics", "lineage")

# The ``--attr`` key charset, mirroring the inventory id-grammar slug precedent.
_ATTR_KEY_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


def _build_graph(args):
    """Build ``(store, graph, backend)`` for one invocation — pure view of the store.

    ``InventoryStore.read()`` runs the import-if-stale freshness check; ``--dry-run`` is
    threaded so even the derived-index materialization is suppressed when requested
    (reads remain inherently side-effect-free).
    """
    store = InventoryStore(
        project_root=args.project_root,
        store_dir=args.store_dir,
        dry_run=args.dry_run,
    )
    graph = InventoryGraph.from_store(store)
    backend = select_backend(graph)
    return store, graph, backend


def run(args: argparse.Namespace) -> int:
    """Execute one read verb. Returns the process exit code (0 on success).

    Builds the store/graph/backend, dispatches the verb, and prints the JSON result on
    stdout. Named faults raise and are mapped to exit codes by :func:`main`; no partial
    output is emitted on a fault (the ``print`` is the final statement).
    """
    attr_pairs = _parse_attrs(getattr(args, "attr", None))
    store, graph, backend = _build_graph(args)
    result = _dispatch(args, store, graph, backend, attr_pairs)
    # ``lineage --format dot`` is a pre-rendered DOT document (a str); every other verb
    # returns a JSON-serializable mapping. DOT is emitted verbatim (it is not JSON).
    if isinstance(result, str):
        print(result)
    else:
        print(json.dumps(result, sort_keys=True))
    return 0


def _parse_attrs(raw):
    """Parse repeatable ``--attr key=value`` tokens into validated ``(key, value)`` pairs.

    Each token splits on the **first** ``=`` (so a value may itself contain ``=``). A
    token without ``=`` is a usage error (exit 2) naming the bad token. The key is
    validated against ``[a-zA-Z0-9_-]+``; a non-matching key is a usage error naming the
    bad key. The value is otherwise unconstrained — it is bound as a SQLite parameter
    downstream, so quotes / SQL / JSON-path metacharacters are inert.
    """
    if not raw:
        return []
    pairs = []
    for token in raw:
        if "=" not in token:
            raise StoreError("USAGE", f"--attr expects key=value, got: {token}")
        key, value = token.split("=", 1)
        if not _ATTR_KEY_RE.match(key):
            raise StoreError("USAGE", f"--attr key must match [a-zA-Z0-9_-]+, got: {key}")
        pairs.append((key, value))
    return pairs


def _apply_attr_filter(ids, store, attr_pairs):
    """Intersect ``ids`` (sorted) with the metadata-filter match set, preserving order."""
    if not attr_pairs:
        return ids
    matched = store.filter_ids_by_metadata(attr_pairs)
    return [i for i in ids if i in matched]


def _dispatch(args, store, graph, backend, attr_pairs):
    """Resolve the verb to its JSON-serializable result dict.

    Id-taking verbs **probe existence first** (``ENTITY_NOT_FOUND``) before computing,
    so a query on an absent id fails visibly rather than returning an empty/ambiguous
    result (Principle 6). The transitive verb (``requires``) runs cycle detection up
    front so a ``DEPENDENCY_CYCLE`` surfaces as exit 2. The ``--attr`` metadata filter
    is intersected with the candidate id set of every id-list-emitting verb.
    """
    verb = args.command

    if verb == "metrics":
        return {"metrics": backend.metrics()}

    if verb == "lineage":
        return _lineage(graph, args.format)

    if verb == "ready":
        return {"ready": _apply_attr_filter(backend.ready(), store, attr_pairs)}

    # Id-taking verbs from here on.
    node_id = args.id
    _require_node(graph, node_id)

    if verb == "upstream":
        return {
            "upstream": _apply_attr_filter(backend.upstream(node_id), store, attr_pairs)
        }

    if verb == "downstream":
        return {
            "downstream": _apply_attr_filter(
                backend.downstream(node_id), store, attr_pairs
            )
        }

    if verb == "requires":
        # Transitive upstream closure. Detect a cycle first so the named
        # DEPENDENCY_CYCLE surfaces (exit 2) instead of a silently-bounded closure.
        backend.detect_cycle()
        return {
            "requires": _apply_attr_filter(
                backend.ancestors(node_id), store, attr_pairs
            )
        }

    if verb == "blockers":
        # The subset of direct upstreams that are not themselves topologically ready.
        # "Unresolved" is defined purely topologically (a direct upstream whose own
        # upstreams are unsatisfied) — no phase/lifecycle state is consulted
        # (Principle 2). An upstream that is itself ready is not a blocker.
        ready_set = set(backend.ready())
        blockers = sorted(u for u in backend.upstream(node_id) if u not in ready_set)
        return {"blockers": _apply_attr_filter(blockers, store, attr_pairs)}

    if verb == "deps":
        # Declared dependency edges, read from the entity's own StoreRecord (distinct
        # from the one-hop graph upstream, which would also include materialized
        # placeholders — deps is exactly what the record declares).
        record = _find_record(store, node_id)
        upstreams = sorted(record.upstreams) if record else []
        return {"deps": _apply_attr_filter(upstreams, store, attr_pairs)}

    if verb == "show":
        record = _find_record(store, node_id)
        return {
            "id": node_id,
            "entity_type": graph.entity_type(node_id),
            "upstreams": sorted(record.upstreams) if record else [],
            "metadata": graph.metadata(node_id),
            "placeholder": graph.is_placeholder(node_id),
        }

    raise StoreError("UNKNOWN_COMMAND", verb)  # pragma: no cover - argparse-restricted


def _find_record(store, node_id: str):
    """Return the ``StoreRecord`` for ``node_id`` from the store, or ``None``.

    A graph node may be a materialized placeholder (a dangling upstream with no record);
    such a node has no declared deps, hence ``None`` here yields an empty deps list.
    """
    for record in store.read():
        if record.id == node_id:
            return record
    return None


def _dot_escape(value: str) -> str:
    """Escape a string for safe inclusion inside a double-quoted DOT identifier.

    Backslash-escapes ``\\`` and ``"`` and replaces newlines/carriage-returns with the
    literal ``\\n`` escape so an id/label containing quotes or newlines cannot terminate
    a node statement or inject a new one (defense-in-depth — the id grammar already
    forbids control chars in real ids, but labels/metadata-derived strings are covered
    too). Order matters: the backslash is escaped first so a ``"`` -> ``\\"`` rewrite is
    not double-escaped.
    """
    out = value.replace("\\", "\\\\")
    out = out.replace('"', '\\"')
    out = out.replace("\n", "\\n").replace("\r", "\\n")
    return out


def _lineage(graph, fmt: str):
    """Backend-neutral lineage export. Returns a dict (json) or a DOT string (dot).

    Nodes carry ``id``/``entity_type``/``metadata``/``placeholder``; edges are
    ``{"from": downstream, "to": upstream}``. Both forms are sorted for determinism.
    JSON escaping is inherent (``json.dumps``); the DOT form escapes every id via
    :func:`_dot_escape`.
    """
    node_ids = sorted(graph.nodes())
    nodes = [
        {
            "id": node_id,
            "entity_type": graph.entity_type(node_id),
            "metadata": graph.metadata(node_id),
            "placeholder": graph.is_placeholder(node_id),
        }
        for node_id in node_ids
    ]
    edges = [
        {"from": downstream, "to": upstream}
        for downstream, upstream in sorted(graph.edges())
    ]

    if fmt == "json":
        return {"nodes": nodes, "edges": edges}

    # fmt == "dot": every id wrapped in escaped double quotes.
    lines = ["digraph lineage {"]
    for node_id in node_ids:
        lines.append(f'  "{_dot_escape(node_id)}";')
    for downstream, upstream in sorted(graph.edges()):
        lines.append(f'  "{_dot_escape(downstream)}" -> "{_dot_escape(upstream)}";')
    lines.append("}")
    return "\n".join(lines)


def _require_node(graph, node_id: str) -> None:
    """Probe-before-emit: raise ``ENTITY_NOT_FOUND`` when ``node_id`` is absent."""
    if not graph.has_node(node_id):
        raise StoreError(ENTITY_NOT_FOUND, node_id)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="inventory_query",
        description="Multi-verb read CLI over the inventory graph (JSON on stdout).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def _common(p):
        p.add_argument("--project-root", default=".")
        p.add_argument("--store-dir", dest="store_dir", default="inventory")
        p.add_argument("--dry-run", dest="dry_run", action="store_true")
        p.add_argument("--attr", dest="attr", action="append", default=None)

    for verb in _ID_VERBS:
        p = sub.add_parser(verb)
        p.add_argument("id")
        _common(p)

    for verb in ("ready", "metrics"):
        p = sub.add_parser(verb)
        _common(p)

    p_lineage = sub.add_parser("lineage")
    p_lineage.add_argument(
        "--format", dest="format", choices=["dot", "json"], default="json"
    )
    _common(p_lineage)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse ``argv`` and run the verb. Returns the process exit code.

    Argparse emits its own usage error (exit 2) for an unknown verb/flag by raising
    ``SystemExit(2)``. Named runtime faults are caught and mapped to their exit code.
    """
    args = _build_parser().parse_args(argv)
    try:
        return run(args)
    except (StoreError, PathEscape, LifecycleError) as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


__all__ = ["main", "run"]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
