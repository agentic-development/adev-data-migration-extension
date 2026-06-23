"""``InventoryStore``: the single-writer sync facade over JSONL truth + SQLite index.

The store is a *pure function of its on-disk truth* (constitution Principle 2):

* ``inventory.jsonl`` (git-tracked) is the source of truth;
* ``inventory.db`` (gitignored) is a derived, regenerable read index;
* reads serve from the DB after a cheap content-hash freshness check against the
  JSONL; a stale or missing DB triggers a re-import; ``import``/``flush`` are no-ops
  when the source hash is unchanged.

It is the **single-writer chokepoint** and the sole ``DUPLICATE_ENTITY_ID`` /
``INVALID_ENTITY_ID`` / ``INVALID_METADATA`` guard. Dangling upstreams are *counted*
and surfaced in the structured summary, never dropped (Principle 6).

All four store paths (jsonl read, jsonl write, db open, db-wal/db-shm) are screened
through :func:`path_safety.safe_resolve`; the explicit symlinked-leaf rejection on the
write and db-open leaves is added in Task 6.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Dict, List

from path_safety import safe_resolve

from path_safety import PathEscape
from phase_contract_errors import PATH_ESCAPE

from . import db as db_mod
from .errors import DUPLICATE_ENTITY_ID, StoreError
from .jsonl_io import read_jsonl, write_jsonl
from .record import StoreRecord, to_canonical_json, to_canonical_jsonl

_JSONL_NAME = "inventory.jsonl"
_DB_NAME = "inventory.db"


def _content_hash(records: List[StoreRecord]) -> str:
    """Stable content hash of a record set (over its canonical JSONL bytes)."""
    canonical = to_canonical_jsonl(records)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _detect_duplicates(records: List[StoreRecord]) -> None:
    """Raise ``DUPLICATE_ENTITY_ID`` (naming the id) on the first repeated id."""
    seen = set()
    for rec in records:
        if rec.id in seen:
            raise StoreError(DUPLICATE_ENTITY_ID, rec.id)
        seen.add(rec.id)


def _dangling_upstreams(records: List[StoreRecord]) -> List[str]:
    """Return ``from->to`` strings for every upstream referencing an absent id."""
    ids = {r.id for r in records}
    dangling: List[str] = []
    for rec in records:
        for upstream in rec.upstreams:
            if upstream not in ids:
                dangling.append(f"{rec.id}->{upstream}")
    return sorted(dangling)


class InventoryStore:
    """Facade coordinating canonical JSONL truth and the derived SQLite index."""

    def __init__(self, project_root, store_dir="inventory", *, dry_run: bool = False):
        self.project_root = Path(project_root)
        self.dry_run = dry_run
        self._store_dir_rel = store_dir
        # Path containment: the store dir and every leaf must be a root descendant.
        # safe_resolve rejects ``..``/absolute/symlink-target escapes before any IO;
        # _guard translates the PathEscape into a uniform StoreError(PATH_ESCAPE).
        self._store_dir = self._guard(store_dir)
        self.jsonl_path = self._resolve_leaf(_JSONL_NAME)
        self.db_path = self._resolve_leaf(_DB_NAME)

    # -- path safety -------------------------------------------------------

    def _guard(self, candidate) -> Path:
        """Resolve ``candidate`` under the root, re-raising as ``StoreError(PATH_ESCAPE)``.

        ``safe_resolve`` follows symlinks, so a leaf whose symlink target escapes the
        root is rejected here too — uniformly surfaced as a store error.
        """
        try:
            return safe_resolve(self.project_root, candidate)
        except PathEscape as exc:
            raise StoreError(PATH_ESCAPE, exc.message) from None

    def _resolve_leaf(self, name: str) -> Path:
        """Resolve a leaf inside the validated store dir (root-contained)."""
        rel = os.path.relpath(self._store_dir / name, self.project_root)
        return self._guard(rel)

    def _ensure_store_dir(self) -> None:
        """Create the validated store dir if absent (writes are about to happen)."""
        self._store_dir.mkdir(parents=True, exist_ok=True)

    def _guard_write_leaf(self, name: str) -> Path:
        """Re-resolve + reject a symlinked leaf on the write / db-open paths (Task 6).

        Re-resolution at write time (not just construction) closes the window where a
        leaf is swapped for a symlink after the store was built. ``safe_resolve``
        rejects a symlink whose *target* escapes the root; the explicit ``islink``
        check additionally rejects a symlinked leaf whose target is *inside* the root,
        so no write/open is ever redirected through a leaf symlink.
        """
        rel = os.path.relpath(self._store_dir / name, self.project_root)
        resolved = self._guard(rel)
        leaf = self._store_dir / name
        if os.path.islink(leaf):
            raise StoreError(PATH_ESCAPE, f"symlinked-leaf:{name}")
        return resolved

    def _open_db_guarded(self):
        """Open the DB through the leaf guard (rejects a symlinked db leaf on open)."""
        db_path = self._guard_write_leaf(_DB_NAME)
        return db_mod.open_db(db_path)

    # -- freshness ---------------------------------------------------------

    def _jsonl_hash(self) -> str:
        records = read_jsonl(self.jsonl_path)
        return _content_hash(records)

    def _is_fresh(self) -> bool:
        """True when the DB exists and its recorded source hash matches the JSONL."""
        if not self.db_path.exists():
            return False
        conn = self._open_db_guarded()
        try:
            return db_mod.read_source_hash(conn) == self._jsonl_hash()
        finally:
            conn.close()

    # -- import / flush / read --------------------------------------------

    def import_jsonl(self) -> Dict[str, object]:
        """Hash-gated rebuild of the DB from JSONL. No-op when the hash is unchanged.

        Detects ``DUPLICATE_ENTITY_ID`` and counts dangling upstreams (surfaced, not
        dropped). Returns a structured summary.
        """
        records = read_jsonl(self.jsonl_path)
        _detect_duplicates(records)
        source_hash = _content_hash(records)
        dangling = _dangling_upstreams(records)

        summary: Dict[str, object] = {
            "operation": "import",
            "dry_run": self.dry_run,
            "imported": False,
            "entity_count": len(records),
            "dangling_upstreams": dangling,
            "dangling_upstream_count": len(dangling),
            "source_hash": source_hash,
        }

        if self.dry_run:
            summary["would_import"] = not self._is_fresh()
            return summary

        if self._is_fresh():
            return summary  # idempotent fast path: nothing changed

        self._ensure_store_dir()
        conn = self._open_db_guarded()
        try:
            db_mod.write_records(conn, records)
            db_mod.record_source_hash(conn, source_hash)
        finally:
            conn.close()
        summary["imported"] = True
        return summary

    def flush(self) -> Dict[str, object]:
        """Re-serialize the DB's records to canonical JSONL via the atomic writer."""
        summary: Dict[str, object] = {"operation": "flush", "dry_run": self.dry_run}
        if not self.db_path.exists():
            # Nothing derived to flush; the JSONL is already truth.
            summary["flushed"] = False
            return summary
        conn = self._open_db_guarded()
        try:
            records = db_mod.read_records(conn)
        finally:
            conn.close()
        if self.dry_run:
            summary["flushed"] = False
            summary["would_flush"] = True
            return summary
        jsonl_path = self._guard_write_leaf(_JSONL_NAME)
        write_jsonl(jsonl_path, records)
        summary["flushed"] = True
        summary["entity_count"] = len(records)
        return summary

    def write(self, records: List[StoreRecord]) -> Dict[str, object]:
        """Apply a record set: validate, land in the DB, and flush to canonical JSONL."""
        _detect_duplicates(records)
        source_hash = _content_hash(records)
        if self.dry_run:
            return {"operation": "write", "dry_run": True, "entity_count": len(records)}
        self._ensure_store_dir()
        conn = self._open_db_guarded()
        try:
            db_mod.write_records(conn, records)
            db_mod.record_source_hash(conn, source_hash)
        finally:
            conn.close()
        jsonl_path = self._guard_write_leaf(_JSONL_NAME)
        write_jsonl(jsonl_path, records)
        return {"operation": "write", "dry_run": False, "entity_count": len(records)}

    def upsert(self, records: List[StoreRecord]) -> Dict[str, object]:
        """Merge a carried record set into the store by id (subset-safe upsert).

        The single-writer entrypoint bootstrap calls: the read-existing → merge-
        carried-by-id → write step lives entirely inside the store module (so a
        consumer never touches ``inventory.jsonl``/``inventory.db`` directly —
        the access-surface guard stays green).

        Semantics (spec Behavioral Contract paras 1-3):

        * the carried set must be internally unique — a duplicate id WITHIN
          ``records`` raises ``DUPLICATE_ENTITY_ID`` naming the id (the carried
          set is validated *before* any merge);
        * each carried record replaces its same-id existing record **wholesale**
          (upstreams/metadata the new value omits are dropped for that entity).
          De-duping carried-over-existing by id here makes a re-bootstrap a normal
          update, never a ``DUPLICATE_ENTITY_ID`` against the prior write;
        * entities **outside** the carried id-set are preserved untouched, so a
          ``--limit`` / ``--pipelines`` subset never drops the rest of the store;
        * the merged set is written via :meth:`write` (the existing single-writer
          path: id/metadata validation, DB land, atomic canonical JSONL flush).
          ``write`` re-runs the duplicate guard over the full merged set, which is
          safe because the merge already deduped carried-over-existing by id.

        Honors ``--dry-run``: the counts are computed (so the summary reports
        intended writes) but :meth:`write` no-ops, so nothing lands on disk.

        Returns ``{operation, dry_run, created[], updated[], unchanged[],
        dangling_upstreams[], dangling_upstream_count}`` — id lists sorted for
        determinism.
        """
        # 1. The carried set must be internally unique (before any merge).
        _detect_duplicates(records)

        # 2. Read existing truth (rebuilds the DB from JSONL if stale; [] when fresh).
        existing = self.read()
        existing_by_id = {rec.id: rec for rec in existing}
        carried_ids = {rec.id for rec in records}

        # 3. Classify each carried record vs. the existing store (byte-exact).
        created: List[str] = []
        updated: List[str] = []
        unchanged: List[str] = []
        for rec in records:
            prior = existing_by_id.get(rec.id)
            if prior is None:
                created.append(rec.id)
            elif to_canonical_json(prior) == to_canonical_json(rec):
                unchanged.append(rec.id)
            else:
                updated.append(rec.id)

        # 4. Merge: preserve non-carried existing entries + overlay carried by id.
        merged = [rec for rec in existing if rec.id not in carried_ids]
        merged.extend(records)

        # 5. Write through the single-writer path (no-op under dry_run).
        self.write(merged)

        dangling = _dangling_upstreams(merged)
        return {
            "operation": "upsert",
            "dry_run": self.dry_run,
            "created": sorted(created),
            "updated": sorted(updated),
            "unchanged": sorted(unchanged),
            "dangling_upstreams": dangling,
            "dangling_upstream_count": len(dangling),
        }

    def filter_ids_by_metadata(self, pairs) -> "set[str]":
        """Return ids whose ``metadata[key] == value`` for **every** ``(key, value)``.

        Read-only (no write path touched). The equality filter runs as a
        **parameterized** SQLite query over the derived index: the metadata column is a
        JSON object, and each pair is matched with
        ``json_extract(metadata, '$.' || ?) = ?`` — the **key and value are bound as
        parameters**, never string-concatenated into SQL or a JSON-path, so a crafted
        key/value cannot inject (it simply matches no row). Multiple pairs are ANDed.

        The key charset (``[a-zA-Z0-9_-]+``) is validated by the caller (the CLI); this
        method binds whatever it is given as a parameter regardless, so it is safe even
        if called directly. An empty ``pairs`` returns the full id set (no filter).
        """
        if not self._is_fresh():
            self.import_jsonl()
        conn = self._open_db_guarded()
        try:
            if not pairs:
                rows = conn.execute("SELECT id FROM entities").fetchall()
                return {row[0] for row in rows}
            result: "set[str] | None" = None
            for key, value in pairs:
                rows = conn.execute(
                    "SELECT id FROM entities "
                    "WHERE json_extract(metadata, '$.' || ?) = ?",
                    (key, value),
                ).fetchall()
                matched = {row[0] for row in rows}
                result = matched if result is None else (result & matched)
            return result or set()
        finally:
            conn.close()

    def read(self) -> List[StoreRecord]:
        """Serve records from the DB after a freshness probe (import-if-stale).

        Rebuilds the DB from JSONL when it is missing, and re-imports when the JSONL
        content hash differs from the DB's recorded source hash (e.g. after a merge).

        On a store with no committed truth (no JSONL) and no derived DB, returns
        ``[]`` — there is nothing to serve. This also keeps a dry-run read over a
        brand-new store from trying to open a DB it is forbidden to create.
        """
        if not self._is_fresh():
            if not self.jsonl_path.exists() and not self.db_path.exists():
                return []
            self.import_jsonl()
        if not self.db_path.exists():
            # import_jsonl no-op'd (dry-run) without landing a DB; nothing to serve.
            return []
        conn = self._open_db_guarded()
        try:
            return db_mod.read_records(conn)
        finally:
            conn.close()
