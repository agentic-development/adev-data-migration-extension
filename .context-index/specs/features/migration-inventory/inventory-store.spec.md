---
charter: migration-inventory
status: validated
kind: behavioral
milestone: v1
created: 2026-06-23
updated: 2026-06-23
revision: 2
charter-revision: 2
source-manifest:
  sha: "4c459fa"
  files:
    - .gitignore
    - extensions/data-migration/engine/inventory/__init__.py
    - extensions/data-migration/engine/inventory/__main__.py
    - extensions/data-migration/engine/inventory/db.py
    - extensions/data-migration/engine/inventory/errors.py
    - extensions/data-migration/engine/inventory/jsonl_io.py
    - extensions/data-migration/engine/inventory/record.py
    - extensions/data-migration/engine/inventory/store.py
    - extensions/data-migration/engine/tests/test_inventory_db.py
    - extensions/data-migration/engine/tests/test_inventory_fixture_target.py
    - extensions/data-migration/engine/tests/test_inventory_jsonl_io.py
    - extensions/data-migration/engine/tests/test_inventory_path_safety.py
    - extensions/data-migration/engine/tests/test_inventory_record.py
    - extensions/data-migration/engine/tests/test_inventory_store.py
  computed-at: "2026-06-23T14:03:48.072Z"
drift_detected: true
---

# Live Spec: Inventory Store (JSONL source of truth + derived SQLite index + sync)

The foundational persistence layer of `migration-inventory`. It owns *where* entity
topology and metadata live and *how* they are read and written, so the graph, read CLI,
and driver write surface (separate specs) all sit on a single, conflict-resolvable store.
The store is the system of record for **dependency topology + entity metadata only** —
phase/lifecycle state stays with `migration-engine`, work-tracking with the task backend.

## Behavioral Contract

The store keeps a git-tracked, canonical `inventory.jsonl` as the source of truth and a
gitignored SQLite file (`inventory.db`) as a derived, regenerable read index. Reads serve
from the DB after a cheap freshness check against the JSONL; writes apply to the DB and
flush back to canonical JSONL atomically. The store is a pure function of its on-disk truth:
re-reading is idempotent, the index can be deleted and rebuilt with no loss, and a `git`
merge of the JSONL is picked up automatically on the next read.

The persisted entity shape is `{id, entity_type, upstreams[], metadata{}}`. `metadata` is an
opaque dict the store round-trips verbatim and never interprets. (Exposing this shape through
the canonical `backends.EntityRecord.metadata` field is the approval-gated cross-module change
tracked in the charter; this spec defines the store-layer persistence and may use a
store-local record until that gate lands.)

The store is the **single-writer chokepoint** for topology + metadata, so the
JSON-serializability guard for `metadata` lives **here** (`INVALID_METADATA`), even though
higher layers (`entity-metadata-field`, `driver-write-surface`) validate before calling in.
Because `inventory.jsonl` is **git-tracked** and `metadata` is opaque, metadata MUST reference
credentials **by env-var name only** (constitution Principle 4) — the store never inspects
values, so a literal secret written into `metadata` would be committed; consumers are
responsible for keeping secrets out of the bag.

**Scope note (engine-read-realignment gate).** This spec makes the inventory store the
*declared* source of truth for topology + metadata, but it does **not** rewire
`migration-engine`, which today reads topology through the task-backend `EntitySource`.
Re-pointing the engine's frontier/edge reads at this store is the charter's third approval gate
and is **deferred to a future migration-engine spec** — not delivered in this set. Until it
lands, the engine continues to read via `EntitySource`; this spec does not introduce a second
out-of-band topology reader.

## System Constitution Reference

- **Principle 2 — Disk is the only truth (idempotency).** The DB is derived; the JSONL is
  truth; every read recomputes freshness from disk; `import`/`flush` are no-ops when nothing
  changed. No private cross-invocation state.
- **Principle 3 — Backend/tooling-agnostic, stdlib-first.** Storage uses `sqlite3` (Python
  stdlib) — no new dependency, no vendor concept in the schema. No source-system/cloud/target
  names appear as columns or keys.
- **Principle 4 — Credentials by name only.** `metadata` is opaque + git-tracked; the spec
  documents that it must hold env-var **names**, never literal secrets.
- **Principle 6 — Fail visibly.** Duplicate ids, malformed JSONL lines, dangling upstreams,
  and failed migrations are surfaced with named errors / counted lists — never silently
  dropped or last-wins-merged.
- **Coding Standards.** Single-writer (all writes through the store API); atomic temp-write +
  rename **into the already-validated store dir** (not `$TMPDIR`); path containment via the
  existing `path_safety.safe_resolve`/`safe_open` helper applied to **all four** store paths
  (jsonl read, jsonl write, `inventory.db` open, db-wal/db-shm) — reject `..`/absolute/
  unresolved-symlink escapes, including a symlinked leaf on the write and DB-open paths;
  `--dry-run` writes nothing; structured JSON summary; named error codes; uniform exit codes
  (`0` success/no-op, `2` fail-fast).

## Actionable Task Map

| Task | Description | Complexity |
|------|-------------|------------|
| Store record + canonical serializer | `{id, entity_type, upstreams, metadata}`; deterministic JSON (sorted keys, sorted by id, trailing newline) | M |
| JSONL reader/writer (atomic) | Parse/emit `inventory.jsonl`; temp-write + `os.replace` | M |
| SQLite schema + migrations | `entities` (+ JSON `metadata`), `edges` (indexed), `PRAGMA user_version` forward migrations | M |
| `import` (JSONL → DB) | Hash/mtime-gated rebuild; records source-hash on the DB | M |
| `flush` (DB → JSONL) | Canonical re-serialize after writes | S |
| Path-safety guard | Reject `..`/absolute/unresolved-symlink escapes at every store path | S |
| Fault surfacing | Duplicate-id, malformed-line, dangling-upstream detection + counted output | M |
| Fixture-target test | Round-trip + sync against the `adev-migrations-eval` fixture entities | M |
| Unit tests | Determinism, idempotency, atomicity, freshness, path safety | M |

## Visual Expectations

None — this is a library + CLI persistence layer with no UI surface.

## Acceptance Criteria

- [ ] Every behavior below has at least one automated test.
- [ ] Re-flushing unchanged data produces **byte-identical** `inventory.jsonl` (determinism).
- [ ] `import`/`flush` are verified no-ops when the source hash is unchanged (idempotency).
- [ ] A deleted `inventory.db` is rebuilt from `inventory.jsonl` on the next read.
- [ ] A JSONL change (simulating a merge) is auto-imported on the next read without manual steps.
- [ ] Path-escape attempts fail with `PATH_ESCAPE` and write nothing.
- [ ] Duplicate / malformed records fail visibly with the named error and the offending id/line.
- [ ] At least one acceptance check runs against the `adev-migrations-eval` fixture entities.
- [ ] `.gitignore` ignores `inventory.db`, `inventory.db-wal`, `inventory.db-shm`.
- [ ] All quality gates pass (`pytest -q`, `ruff check .`); no constitutional violations.

## Preconditions

- The repo root is resolvable and the configured store directory (default
  `<repo-root>/inventory/`) is a repo-root descendant.
- `sqlite3` (stdlib) is importable; no third-party dependency is required.
- `inventory.jsonl`, when present, is the authoritative source; `inventory.db`, when present,
  is treated as derived and discardable.

## Behaviors

- **When** entities are written and the store flushes, **then** `inventory.jsonl` holds one
  canonical JSON object per entity, sorted by `id` with sorted keys and a trailing newline
  (deterministic, byte-stable output).
- **When** a read occurs and `inventory.jsonl`'s content hash matches the DB's recorded source
  hash, **then** no re-import happens and the existing DB is served (idempotent fast path).
- **When** `inventory.jsonl`'s content hash differs from the DB's recorded source hash (e.g.
  after a `git pull`/merge), **then** the store re-imports JSONL → DB before serving.
- **When** `inventory.db` is absent but `inventory.jsonl` exists, **then** a read regenerates
  the DB from the JSONL (derived index rebuilt from truth).
- **When** a write is applied, **then** it lands in the DB and is flushed to `inventory.jsonl`
  via temp-file + atomic rename; a crash mid-write leaves the prior committed JSONL intact.
- **When** the DB's `user_version` is older than the current schema, **then** forward
  migrations are applied idempotently and `user_version` is updated.
- **When** entities are read, **then** records are returned as `{id, entity_type, upstreams,
  metadata}` with `metadata` defaulting to `{}` when absent.
- **When** two records in `inventory.jsonl` share the same `id`, **then** import fails with
  `DUPLICATE_ENTITY_ID` naming the id (no silent last-wins).
- **When** a record's `id` violates the `<entity_type>:<slug>` grammar, contains control
  characters or newlines, or exceeds the length bound, **then** import fails with
  `INVALID_ENTITY_ID` naming the id. (The store is the sole id-grammar validator; the graph
  layer does not re-validate.)
- **When** a record's `metadata` holds a non-JSON-serializable value, **then** the store
  rejects it with `INVALID_METADATA` naming the key (the store is the single-writer
  serialization guard).
- **When** a JSONL line is not valid JSON or lacks required keys, **then** import fails with
  `MALFORMED_JSONL` naming the line number.
- **When** an `upstreams` entry references an id absent from the entity set, **then** the
  dangling upstream is recorded and counted in the structured output (surfaced, not dropped).
  (The `InventoryGraph` additionally materializes it as a placeholder node per
  `typed-node-graph`; the store only counts.)
- **When** any store path escapes the repo root (`..`, absolute, unresolved symlink) — including
  a symlinked `inventory.jsonl`/`inventory.db` leaf on the write or DB-open path — **then** the
  operation fails with `PATH_ESCAPE` and writes nothing.
- **When** invoked with `--dry-run`, **then** the store reports what it would import/flush and
  writes nothing to disk.

## Postconditions

- `inventory.jsonl` is canonical: id-sorted, key-sorted, one object per line, trailing newline.
- `inventory.db` exists, its `user_version` equals the current schema version, and its recorded
  source hash equals the current `inventory.jsonl` hash.
- Reads reflect the latest committed truth; no partial/torn file is ever observable.
- Surfaced faults (duplicates rejected, dangling upstreams counted) appear in the JSON summary.

## Error Cases

| Condition | Expected behavior | Exit code |
|-----------|-------------------|-----------|
| Store path escapes repo root (`..`/absolute/symlink) | `PATH_ESCAPE`; nothing written | 2 |
| Duplicate `id` across JSONL records | `DUPLICATE_ENTITY_ID` naming the id | 2 |
| `id` violates grammar / has control chars / over length | `INVALID_ENTITY_ID` naming the id | 2 |
| Non-JSON-serializable `metadata` value | `INVALID_METADATA` naming the key | 2 |
| JSONL line not valid JSON / missing required keys | `MALFORMED_JSONL` naming the line number | 2 |
| Schema forward-migration fails | `SCHEMA_MIGRATION_FAILED` naming the from/to version | 2 |
| Dangling upstream (referenced id absent) | recorded + counted in summary; operation continues | 0 |
| `import`/`flush` with no changes | no-op; nothing written | 0 |
