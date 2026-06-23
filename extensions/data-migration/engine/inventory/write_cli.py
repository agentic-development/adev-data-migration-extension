"""``inventory_write`` CLI: the sanctioned single-writer write surface.

The mutating counterpart to ``inventory.query_cli`` — the **only** path drivers and the
engine use to change inventory metadata and dependency topology (constitution
Principle 2: disk is truth; all mutations route through the store). Every verb rebuilds
an :class:`InventoryStore` from disk, applies the change in memory to the current
``StoreRecord`` set, and persists via the single-writer ``InventoryStore.write()``
(which re-runs the duplicate / ``INVALID_METADATA`` serializability guard, the
four-path ``PATH_ESCAPE`` safety, and the atomic temp+rename flush). This module adds
**no separate path handling** — it inherits the store's guarantees.

Verbs:

* ``set-metadata <id> key=value`` — set ``metadata[key]`` on an existing entity. The
  ``value`` is parsed as a **bounded** JSON literal (``json.loads`` with a
  ``parse_constant`` rejecting ``Infinity``/``NaN``/``-Infinity`` plus max-byte-length
  and max-nesting-depth guards → ``INVALID_METADATA``), else stored as a string. A
  high-confidence secret pattern is rejected with ``METADATA_SECRET_SUSPECTED`` before
  any write (Principle 4 — credentials by env-var name only).
* ``add-dep <from> <to>`` — add the ``from`` depends-on ``to`` edge. Rejects any edge
  that would create a cycle (``DEPENDENCY_CYCLE``, nothing written) and is an idempotent
  no-op when the edge already exists.
* ``remove-dep <from> <to>`` — remove the edge; removing a missing edge is a no-op.

Exit-code convention (engine-wide): ``0`` on success / idempotent no-op, ``2`` on a
fail-fast fault (``ENTITY_NOT_FOUND``, ``DEPENDENCY_CYCLE``, ``INVALID_METADATA``,
``METADATA_SECRET_SUSPECTED``, ``PATH_ESCAPE``, or argparse's own usage error). On a
fault, ``CODE:message`` is printed to stderr and **no partial write** occurs (every
verb validates before calling ``store.write``).

Usage::

    python -m inventory.write_cli set-metadata <id> key=value [--project-root .] ...
    python -m inventory.write_cli add-dep <from> <to> [--project-root .] ...
    python -m inventory.write_cli remove-dep <from> <to> [--project-root .] ...
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from path_safety import PathEscape

from lifecycle_errors import LifecycleError

from .errors import ENTITY_NOT_FOUND, INVALID_METADATA, METADATA_SECRET_SUSPECTED, StoreError
from .store import InventoryStore

# Bounded-value guards for ``set-metadata`` (Principle 6: over-bounds fails visibly,
# no silent partial coercion). The byte bound caps a single metadata value; the depth
# bound caps JSON nesting so an adversarial deeply-nested literal cannot be stored.
MAX_VALUE_BYTES = 8192
MAX_NESTING_DEPTH = 32

# High-confidence secret patterns (deliberately conservative to avoid flagging env-var
# *names*). Matching is on the parsed string value only; on a match we reject with
# METADATA_SECRET_SUSPECTED and never echo the suspected value verbatim.
_SECRET_PATTERNS = (
    re.compile(r"AKIA[0-9A-Z]{16}"),  # AWS access-key id
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}"),  # GitHub personal/oauth/server tokens
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),  # PEM private key header
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),  # Slack token
)


def _build_store(args) -> InventoryStore:
    """Build the single-writer :class:`InventoryStore` for one invocation."""
    return InventoryStore(
        project_root=args.project_root,
        store_dir=args.store_dir,
        dry_run=args.dry_run,
    )


def _require_entity(records, entity_id: str):
    """Probe-before-write: return the record for ``entity_id`` or raise ``ENTITY_NOT_FOUND``.

    Mirrors ``query_cli._require_node`` — a write verb targeting an absent entity fails
    visibly (Principle 6) rather than creating a dangling record or a silent no-op.
    """
    for record in records:
        if record.id == entity_id:
            return record
    raise StoreError(ENTITY_NOT_FOUND, entity_id)


def _reject_constant(token: str):  # pragma: no cover - exercised via json.loads
    """``parse_constant`` hook: reject the JSON-illegal ``Infinity``/``NaN`` constants.

    ``json.loads`` accepts ``Infinity``/``-Infinity``/``NaN`` by default, but they are
    not valid JSON and would break byte-stable JSONL re-serialization, so we treat them
    as a hard ``INVALID_METADATA`` (never a stored float).
    """
    raise ValueError(f"non-JSON constant rejected: {token}")


def _max_depth(value, _depth: int = 1) -> int:
    """Return the maximum container-nesting depth of a parsed JSON value (iterative)."""
    max_seen = 0
    stack = [(value, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > max_seen:
            max_seen = depth
        if isinstance(node, dict):
            for child in node.values():
                stack.append((child, depth + 1))
        elif isinstance(node, list):
            for child in node:
                stack.append((child, depth + 1))
    return max_seen


def _parse_value(key: str, raw: str):
    """Parse a ``set-metadata`` value: a bounded JSON literal when valid, else a string.

    Bounds (each → ``INVALID_METADATA`` naming the key, nothing coerced silently):

    * the raw value byte-length must not exceed :data:`MAX_VALUE_BYTES`;
    * ``Infinity``/``-Infinity``/``NaN`` are rejected via :func:`_reject_constant`;
    * the parsed container nesting must not exceed :data:`MAX_NESTING_DEPTH`.

    A value that is not valid JSON (e.g. a bare word) is stored as the raw string.
    """
    if len(raw.encode("utf-8")) > MAX_VALUE_BYTES:
        raise StoreError(INVALID_METADATA, key)
    try:
        parsed = json.loads(raw, parse_constant=_reject_constant)
    except (ValueError, json.JSONDecodeError):
        # Not valid JSON — a bare word is a string. (A rejected constant raises
        # ValueError from _reject_constant; re-raise as INVALID_METADATA below so an
        # explicit ``Infinity`` is a fail, not a silent string fallback.)
        if raw in ("Infinity", "-Infinity", "NaN"):
            raise StoreError(INVALID_METADATA, key) from None
        return raw
    if _max_depth(parsed) > MAX_NESTING_DEPTH:
        raise StoreError(INVALID_METADATA, key)
    return parsed


def _suspect_secret(value) -> bool:
    """True when ``value`` is a string matching a high-confidence secret pattern.

    Only string values are screened; the patterns are conservative so an env-var
    *name* (e.g. ``AWS_SECRET_ACCESS_KEY``) is not flagged — a literal token is
    (Principle 4). Never logs or echoes the value.
    """
    if not isinstance(value, str):
        return False
    return any(pat.search(value) for pat in _SECRET_PATTERNS)


def _set_metadata(store: InventoryStore, args) -> dict:
    """``set-metadata`` body: parse + screen the value, set ``metadata[key]``, flush."""
    if "=" not in args.assignment:
        raise StoreError("USAGE", f"set-metadata expects key=value, got: {args.assignment}")
    key, raw = args.assignment.split("=", 1)
    value = _parse_value(key, raw)
    if _suspect_secret(value):
        # Never echo the suspected value — name the key only.
        raise StoreError(METADATA_SECRET_SUSPECTED, key)

    records = store.read()
    target = _require_entity(records, args.id)
    value_type = "string" if isinstance(value, str) else "json"
    summary = {
        "operation": "set-metadata",
        "id": args.id,
        "key": key,
        "value_type": value_type,
        "dry_run": args.dry_run,
        "changed": target.metadata.get(key) != value,
    }
    if args.dry_run:
        return summary
    target.metadata[key] = value
    store.write(records)
    return summary


def _add_dep(store: InventoryStore, args) -> dict:
    """``add-dep`` body: cycle-guarded, idempotent edge insertion."""
    records = store.read()
    src = _require_entity(records, getattr(args, "from"))
    _require_entity(records, args.to)
    already = args.to in src.upstreams
    summary = {
        "operation": "add-dep",
        "from": getattr(args, "from"),
        "to": args.to,
        "changed": not already,
        "dry_run": args.dry_run,
    }
    if already:
        return summary  # idempotent no-op (exit 0)
    _guard_no_cycle(records, getattr(args, "from"), args.to)
    if args.dry_run:
        return summary
    src.upstreams.append(args.to)
    store.write(records)
    return summary


def _remove_dep(store: InventoryStore, args) -> dict:
    """``remove-dep`` body: idempotent edge removal."""
    records = store.read()
    src = _require_entity(records, getattr(args, "from"))
    _require_entity(records, args.to)
    present = args.to in src.upstreams
    summary = {
        "operation": "remove-dep",
        "from": getattr(args, "from"),
        "to": args.to,
        "changed": present,
        "dry_run": args.dry_run,
    }
    if not present:
        return summary  # idempotent no-op (exit 0)
    if args.dry_run:
        return summary
    src.upstreams = [u for u in src.upstreams if u != args.to]
    store.write(records)
    return summary


def _guard_no_cycle(records, src_id: str, dst_id: str) -> None:
    """Raise ``DEPENDENCY_CYCLE`` if adding ``src_id -> dst_id`` would close a cycle.

    Builds the candidate edge set (every existing ``(record.id, upstream)`` edge plus
    the proposed ``(src_id, dst_id)`` edge — both in the ``(downstream, upstream)``
    orientation) and runs the plain ``dependency_graph.detect_cycle`` over it, mirroring
    ``inventory.backends.stdlib.detect_cycle``. The check runs **before** any write, so
    a rejected edge changes nothing (Principle 6).
    """
    from dependency_graph import detect_cycle
    from backends.types import DependencyEdge

    edges = {
        DependencyEdge(from_=rec.id, to=up)
        for rec in records
        for up in rec.upstreams
    }
    edges.add(DependencyEdge(from_=src_id, to=dst_id))
    detect_cycle(edges)


def run(args: argparse.Namespace) -> int:
    """Execute one write verb. Returns the process exit code (0 on success/no-op).

    Builds the store, dispatches the verb, and prints the JSON summary on stdout. Named
    faults raise and are mapped to exit codes by :func:`main`; the validate-before-write
    ordering means no partial write is ever flushed on a fault.
    """
    store = _build_store(args)
    if args.command == "set-metadata":
        summary = _set_metadata(store, args)
    elif args.command == "add-dep":
        summary = _add_dep(store, args)
    elif args.command == "remove-dep":
        summary = _remove_dep(store, args)
    else:  # pragma: no cover - argparse restricts choices
        raise StoreError("UNKNOWN_COMMAND", args.command)
    print(json.dumps(summary, sort_keys=True))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="inventory_write",
        description="Single-writer write CLI over the inventory store (JSON on stdout).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def _common(p):
        p.add_argument("--project-root", default=".")
        p.add_argument("--store-dir", dest="store_dir", default="inventory")
        p.add_argument("--dry-run", dest="dry_run", action="store_true")

    p_set = sub.add_parser("set-metadata")
    p_set.add_argument("id")
    p_set.add_argument("assignment", help="key=value")
    _common(p_set)

    for verb in ("add-dep", "remove-dep"):
        p = sub.add_parser(verb)
        # ``from`` is a Python keyword; argparse stores it under the attribute name
        # given by ``dest`` — keep the CLI name ``from`` and read it via getattr.
        p.add_argument("from")
        p.add_argument("to")
        _common(p)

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
