# Implementation Plan: Inventory Store (JSONL source of truth + derived SQLite index + sync)

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-inventory/charter.md
> **Spec:** .context-index/specs/features/migration-inventory/inventory-store.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-23)
> **Platform:** adev extension (Python 3.11+), stdlib `sqlite3` + `json` + `hashlib`, pytest

**Goal:** Build the foundational persistence layer of `migration-inventory` — a git-tracked canonical `inventory.jsonl` source of truth with a gitignored, regenerable derived SQLite index (`inventory.db`) kept in sync by hash-gated `import` (JSONL→DB) and atomic `flush` (DB→JSONL).

**Architecture:** A new `engine/inventory/` package holds a store-local `EntityRecord` (adds an opaque `metadata: dict` without touching the approval-gated `backends.EntityRecord`), a deterministic canonical JSONL serializer, an atomic JSONL reader/writer, a versioned SQLite schema with forward migrations, and the `import`/`flush` sync engine. All four store paths (jsonl read, jsonl write, db open, db-wal/db-shm) are screened through the existing `engine/path_safety.py::safe_resolve` helper — including rejection of a symlinked leaf on the write and DB-open paths. The store is the single-writer chokepoint and the sole `INVALID_METADATA` / `INVALID_ENTITY_ID` / `DUPLICATE_ENTITY_ID` guard. Per the spec's deferred engine-read-realignment gate, this plan does **not** rewire `migration-engine`, which continues to read topology via the task-backend `EntitySource`.

---

## File Structure

**Create:**
- `extensions/data-migration/engine/inventory/__init__.py` — package marker; re-exports `InventoryStore`, `StoreRecord`, error codes
- `extensions/data-migration/engine/inventory/errors.py` — named store error codes (`DUPLICATE_ENTITY_ID`, `INVALID_ENTITY_ID`, `INVALID_METADATA`, `MALFORMED_JSONL`, `SCHEMA_MIGRATION_FAILED`) + `StoreError(code, message, exit_code)`, mirroring `phase_contract_errors.py`/`backends/errors.py`
- `extensions/data-migration/engine/inventory/record.py` — store-local `StoreRecord{id, entity_type, upstreams[], metadata{}}` + entity-id grammar validation + canonical JSON serializer (sorted keys, id-sort, trailing newline)
- `extensions/data-migration/engine/inventory/jsonl_io.py` — atomic JSONL reader/writer (parse with line-number tracking; temp-write + `os.replace` into the validated store dir)
- `extensions/data-migration/engine/inventory/db.py` — SQLite schema (`entities`, indexed `edges`, `meta`), `PRAGMA user_version` forward migrations, source-hash record
- `extensions/data-migration/engine/inventory/store.py` — `InventoryStore` facade: path-safety on all four paths, freshness check, hash-gated `import`, atomic `flush`, read API, fault counting, `--dry-run`
- `extensions/data-migration/engine/inventory/__main__.py` — argv CLI shim (`import`/`flush`/`read`, `--project-root`, `--store-dir`, `--dry-run`, JSON stdout, uniform exit codes)
- `extensions/data-migration/engine/tests/test_inventory_record.py` — record + canonical serializer + id-grammar + metadata-serializability unit tests
- `extensions/data-migration/engine/tests/test_inventory_jsonl_io.py` — JSONL parse/emit, malformed-line, atomic-rename unit tests
- `extensions/data-migration/engine/tests/test_inventory_db.py` — schema, forward-migration, source-hash unit tests
- `extensions/data-migration/engine/tests/test_inventory_store.py` — import/flush idempotency, freshness fast-path, rebuild-on-missing-db, merge-auto-import, dangling-upstream counting, dry-run unit tests
- `extensions/data-migration/engine/tests/test_inventory_path_safety.py` — path-escape (`..`/absolute/symlinked leaf on write + db-open) tests
- `extensions/data-migration/engine/tests/test_inventory_fixture_target.py` — round-trip + sync against `adev-migrations-eval` fixture entities

**Modify:**
- `.gitignore` — add `inventory.db`, `inventory.db-wal`, `inventory.db-shm` (and any nested `inventory/inventory.db*`)

**Reference (read, do not modify):**
- `extensions/data-migration/engine/path_safety.py` — reuse `safe_resolve` for ALL store paths; `PathEscape`/`PATH_ESCAPE` is the canonical escape error
- `extensions/data-migration/engine/phase_contract_errors.py` — `ContractError`/`bound_echo`/exit-code convention to mirror in `inventory/errors.py`
- `extensions/data-migration/engine/backends/types.py:82-92` — `validate_entity_id` + id grammar (`<entity_type>:<slug>`) to match exactly; store is the sole id validator
- `extensions/data-migration/engine/phase_ready.py` — CLI shape (argparse, JSON stdout, `main()` error→exit-code mapping) to follow
- `extensions/data-migration/engine/tests/test_frontier_fixture_target.py` — fixture-target test pattern + how the `adev-migrations-eval` entity set is referenced
- `fixtures/adev-migrations-eval/` — fixture submodule providing the canonical entities

## Context Packets

### Task 1 Context (store error codes)
- Spec: inventory-store.spec.md (Error Cases table; Behaviors block)
- Charter: charter.md (capability: Inventory store)
- Source files: `engine/phase_contract_errors.py` (full — mirror `ContractError`/`bound_echo`/exit-code 0/2), `engine/backends/errors.py` (signatures)

### Task 2 Context (StoreRecord + canonical serializer + id grammar)
- Spec: inventory-store.spec.md (persisted shape lines 29-34; Behaviors: canonical output, id grammar `INVALID_ENTITY_ID`, metadata `INVALID_METADATA`)
- Source files: `engine/backends/types.py:82-92` (full — reuse exact id grammar), Task 1 `inventory/errors.py` (signatures)
- Constitution: Principle 4 (credentials by name; metadata opaque, never inspected), Principle 6 (fail visibly)

### Task 3 Context (atomic JSONL reader/writer)
- Spec: inventory-store.spec.md (Behaviors: canonical JSONL, atomic temp-write + rename, `MALFORMED_JSONL` naming line number; Postconditions: no torn file)
- Source files: `engine/path_safety.py` (full — `safe_resolve`), Task 2 `inventory/record.py` (signatures), Task 1 `inventory/errors.py` (signatures)

### Task 4 Context (SQLite schema + forward migrations)
- Spec: inventory-store.spec.md (Behaviors: `user_version` forward migrations, recorded source hash; Postconditions)
- Charter: charter.md (entities table + JSON metadata column + indexed edges + `PRAGMA user_version`)
- Source files: Task 2 `inventory/record.py` (signatures), Task 1 `inventory/errors.py` (`SCHEMA_MIGRATION_FAILED`)

### Task 5 Context (InventoryStore import/flush sync facade)
- Spec: inventory-store.spec.md (entire Behaviors block; Postconditions; dangling-upstream counting; `--dry-run`)
- Source files: `engine/path_safety.py` (full), Tasks 2-4 modules (signatures), Constitution Principle 2 (idempotency/freshness)

### Task 6 Context (path-safety guard wiring on all four paths)
- Spec: inventory-store.spec.md (Behaviors: `PATH_ESCAPE` incl. symlinked leaf on write/db-open; System Constitution Reference Coding Standards)
- Source files: `engine/path_safety.py` (full — `safe_resolve` + `safe_open`), `engine/tests/test_path_safety.py` (test patterns)

### Task 7 Context (CLI shim)
- Spec: inventory-store.spec.md (structured JSON summary; uniform exit codes; `--dry-run`)
- Source files: `engine/phase_ready.py` (full — argparse + `main()` error mapping), Task 5 `inventory/store.py` (signatures)

### Task 8 Context (fixture-target test)
- Spec: inventory-store.spec.md (acceptance: at least one check against `adev-migrations-eval` fixture)
- Source files: `engine/tests/test_frontier_fixture_target.py` (full — fixture wiring pattern), `fixtures/adev-migrations-eval/` (entity set), Task 5 `inventory/store.py` (signatures)

### Task 9 Context (.gitignore derived-index entries)
- Spec: inventory-store.spec.md (acceptance: `.gitignore` ignores `inventory.db`/`-wal`/`-shm`)
- Source files: `.gitignore` (full)

## Parallelization

- Group A (sequential foundation): Task 1 → Task 2 (record depends on error codes)
- Group B (sequential, depends on A): Task 3 → Task 4 → Task 5 (sync facade depends on jsonl_io + db)
- Group C (depends on B): Task 6 (path-safety wiring) and Task 7 (CLI) and Task 8 (fixture-target) — each depends on Task 5; mutually independent once Task 5 lands
- Group D (independent): Task 9 (.gitignore) — no overlap with any other task; may run anytime

Group D can run in parallel with everything. Within C, Tasks 6/7/8 can run concurrently.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Store error codes module | small | unit | — | 1 create, 0 modify |
| 2 | StoreRecord + canonical serializer + id grammar | medium | unit | Task 1 | 1 create, 1 test |
| 3 | Atomic JSONL reader/writer | medium | unit | Task 2 | 1 create, 1 test |
| 4 | SQLite schema + forward migrations | medium | unit | Task 2 | 1 create, 1 test |
| 5 | InventoryStore import/flush sync facade | large | unit | Task 3, Task 4 | 1 create, 1 test |
| 6 | Path-safety guard on all four store paths | small | unit | Task 5 | 0 create, 1 test |
| 7 | CLI shim (import/flush/read) | medium | unit | Task 5 | 2 create |
| 8 | Fixture-target round-trip + sync test | medium | unit | Task 5 | 1 test |
| 9 | .gitignore derived-index entries | small | unit | — | 1 modify |

---

## Task Structure

### Task 1: Store error codes module [specialist: none]

**Charter capability:** Inventory store (JSONL truth + SQLite index + sync)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/inventory/errors.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_record.py` (shares this test file with Task 2; Task 1 adds error-construction assertions)

**Tests:** `extensions/data-migration/engine/tests/test_inventory_record.py`

**Context to load:**
- `extensions/data-migration/engine/phase_contract_errors.py` (mirror `ContractError`/`bound_echo`/exit-code convention)
- `extensions/data-migration/engine/backends/errors.py` (sibling error module)

- [ ] **Write failing test** — assert `StoreError("DUPLICATE_ENTITY_ID", "table:x").exit_code == 2`, `str(...) == "DUPLICATE_ENTITY_ID:table:x"`, and that all named codes (`DUPLICATE_ENTITY_ID`, `INVALID_ENTITY_ID`, `INVALID_METADATA`, `MALFORMED_JSONL`, `SCHEMA_MIGRATION_FAILED`) are importable constants whose value equals their identifier.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_record.py`. Expected: FAIL — `No module named 'inventory.errors'`.
- [ ] **Implement** — `inventory/errors.py`: define the named code constants (string == identifier), a `bound_echo` (reuse/import from `phase_contract_errors` to avoid duplication), and `StoreError(Exception)` carrying `code`/`message`/`exit_code` (default 2), rendering `f"{code}:{message}"`.
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_record.py`. Expected: PASS.
- [ ] **Commit** — Branch: `feat/migration-inventory/inventory-store`.
```bash
git add extensions/data-migration/engine/inventory/errors.py extensions/data-migration/engine/tests/test_inventory_record.py
git commit -m "feat(migration-inventory): add inventory store error codes"
```

### Task 2: StoreRecord + canonical serializer + id grammar [specialist: none]
**Depends on:** Task 1

**Charter capability:** Inventory store (JSONL truth + SQLite index + sync); `EntityRecord.metadata` bag (store-local realization only)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/inventory/record.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_record.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_record.py`

**Context to load:**
- `extensions/data-migration/engine/backends/types.py:82-92` (reuse the exact `<entity_type>:<slug>` grammar; do NOT re-derive)
- Task 1 `inventory/errors.py`
- Constitution Principle 4 (metadata opaque, env-var names only — never inspect values), Principle 6

- [ ] **Write failing test** — (a) `to_canonical_json` of a record emits sorted keys; (b) serializing a list of records yields id-sorted, one-object-per-line, trailing-newline, byte-identical output across two calls; (c) an id violating the grammar / with control chars / over the length bound raises `StoreError("INVALID_ENTITY_ID", <id>)`; (d) a `metadata` value that is not JSON-serializable (e.g. `{"k": object()}`) raises `StoreError("INVALID_METADATA", "k")` naming the key; (e) a record read with absent metadata defaults to `{}`.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_record.py`. Expected: FAIL — `No module named 'inventory.record'`.
- [ ] **Implement** — `inventory/record.py`: `StoreRecord` dataclass `{id, entity_type, upstreams: list, metadata: dict}` with `metadata` defaulting to `{}`; `validate_id` reusing the grammar from `backends.types` (plus control-char/length checks) raising `INVALID_ENTITY_ID`; a metadata JSON-serializability guard raising `INVALID_METADATA` naming the offending key; `to_canonical_json(record)` and `to_canonical_jsonl(records)` using `json.dumps(..., sort_keys=True, separators=(",", ":"))`, id-sort, and trailing newline.
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_record.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/inventory/record.py extensions/data-migration/engine/tests/test_inventory_record.py
git commit -m "feat(migration-inventory): add store record + canonical serializer + id/metadata guards"
```

### Task 3: Atomic JSONL reader/writer [specialist: none]
**Depends on:** Task 2

**Charter capability:** Inventory store (sync mechanics — atomic single-writer)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/inventory/jsonl_io.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_jsonl_io.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_jsonl_io.py`

**Context to load:**
- `extensions/data-migration/engine/path_safety.py` (`safe_resolve`)
- Task 2 `inventory/record.py`, Task 1 `inventory/errors.py`

- [ ] **Write failing test** — (a) `read_jsonl` parses a well-formed file into `StoreRecord`s; (b) a line that is not valid JSON or missing a required key raises `StoreError("MALFORMED_JSONL", <line-number>)` naming the 1-based line; (c) `write_jsonl` produces canonical bytes and uses a temp file + `os.replace` in the same dir (assert no `*.tmp` remains and that a simulated mid-write crash leaves the prior file intact — e.g. patch `os.replace` to raise and assert the original content survives).
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_jsonl_io.py`. Expected: FAIL — `No module named 'inventory.jsonl_io'`.
- [ ] **Implement** — `inventory/jsonl_io.py`: `read_jsonl(path)` tracking line numbers and raising `MALFORMED_JSONL`; `write_jsonl(path, records)` serializing via Task 2's canonical serializer, writing to `<path>.<pid>.tmp` in the same (already path-validated) directory and `os.replace`-ing into place. Reader/writer accept pre-resolved paths (path validation is the store's job, Task 6).
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_jsonl_io.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/inventory/jsonl_io.py extensions/data-migration/engine/tests/test_inventory_jsonl_io.py
git commit -m "feat(migration-inventory): add atomic JSONL reader/writer"
```

### Task 4: SQLite schema + forward migrations [specialist: none]
**Depends on:** Task 2

**Charter capability:** Inventory store (derived SQLite index; versioned schema)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/inventory/db.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_db.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_db.py`

**Context to load:**
- Task 2 `inventory/record.py`, Task 1 `inventory/errors.py` (`SCHEMA_MIGRATION_FAILED`)
- Charter (entities + JSON metadata column + indexed edges + `PRAGMA user_version`)

- [ ] **Write failing test** — (a) opening a fresh DB creates `entities`, `edges` (indexed), and a `meta` table and sets `PRAGMA user_version` to the current schema version; (b) a DB at an older `user_version` is migrated forward idempotently (run twice = same result, version updated); (c) `record_source_hash`/`read_source_hash` round-trip; (d) writing then reading records reconstructs `{id, entity_type, upstreams, metadata}` with metadata stored as JSON.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_db.py`. Expected: FAIL — `No module named 'inventory.db'`.
- [ ] **Implement** — `inventory/db.py`: `open_db(resolved_path)` (stdlib `sqlite3`), `CURRENT_SCHEMA_VERSION`, an ordered forward-migration ladder keyed on `user_version` wrapped to raise `SCHEMA_MIGRATION_FAILED` (naming from/to) on failure, `entities(id PK, entity_type, metadata JSON)` + `edges(from_id, to_id, INDEX)` + `meta(key, value)` for the source hash, and load/store helpers. Accepts a pre-resolved path.
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_db.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/inventory/db.py extensions/data-migration/engine/tests/test_inventory_db.py
git commit -m "feat(migration-inventory): add versioned SQLite schema + forward migrations"
```

### Task 5: InventoryStore import/flush sync facade [specialist: none]
**Depends on:** Task 3, Task 4

**Charter capability:** Inventory store (sync: import/flush; idempotency; fail-visibly)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/inventory/store.py` and `extensions/data-migration/engine/inventory/__init__.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_store.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_store.py`

**Context to load:**
- `extensions/data-migration/engine/path_safety.py`, Tasks 2-4 modules
- Constitution Principle 2 (idempotency/freshness), Principle 6 (dangling upstreams counted)

- [ ] **Write failing test** — (a) `flush` of unchanged data is byte-identical on re-run (determinism); (b) `import`/`flush` are no-ops when the JSONL content hash equals the DB's recorded hash (assert mtime/no rewrite); (c) deleting `inventory.db` then reading rebuilds it from JSONL; (d) editing `inventory.jsonl` (changed hash, simulating a merge) auto-imports on the next read without manual steps; (e) two records sharing an `id` raise `DUPLICATE_ENTITY_ID` naming the id; (f) an `upstreams` entry referencing an absent id is counted/listed in the JSON summary and the operation continues (exit 0); (g) `--dry-run` reports planned import/flush and writes nothing.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_store.py`. Expected: FAIL — `No module named 'inventory.store'`.
- [ ] **Implement** — `inventory/store.py`: `InventoryStore(project_root, store_dir)` resolving `jsonl_path`/`db_path` via `safe_resolve` (Task 6 hardens leaf-symlink rejection); content-hash freshness check (`hashlib` over canonical JSONL bytes vs DB-recorded hash); `import_jsonl()` (hash-gated rebuild, `DUPLICATE_ENTITY_ID` detection, dangling-upstream counting into a summary), `flush()` (canonical re-serialize via Task 3 atomic writer), `read()` (freshness probe → import-if-stale → serve from DB, default metadata `{}`), and a `dry_run` flag short-circuiting all writes. Surface a structured summary dict.
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_store.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/inventory/store.py extensions/data-migration/engine/inventory/__init__.py extensions/data-migration/engine/tests/test_inventory_store.py
git commit -m "feat(migration-inventory): add InventoryStore import/flush sync facade"
```

### Task 6: Path-safety guard on all four store paths [specialist: none]
**Depends on:** Task 5

**Charter capability:** Inventory store (Security — path containment on all store paths)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/inventory/store.py` (harden leaf-symlink rejection on write + db-open)
- Test: `extensions/data-migration/engine/tests/test_inventory_path_safety.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_path_safety.py`

**Context to load:**
- `extensions/data-migration/engine/path_safety.py` (`safe_resolve` + `safe_open`)
- `extensions/data-migration/engine/tests/test_path_safety.py` (test patterns)

- [ ] **Write failing test** — (a) a `store_dir` containing `..` or an absolute escape raises `PATH_ESCAPE` and writes nothing; (b) a symlinked `inventory.jsonl` leaf pointing outside the root fails with `PATH_ESCAPE` on the write path; (c) a symlinked `inventory.db` leaf pointing outside the root fails with `PATH_ESCAPE` on the db-open path; (d) the db-wal/db-shm sibling paths are likewise contained. Assert nothing is written on any escape.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_path_safety.py`. Expected: FAIL — leaf-symlink escape not yet rejected on write/db-open.
- [ ] **Implement** — In `inventory/store.py`, route all four paths (jsonl read, jsonl write, db open, db-wal/db-shm) through `safe_resolve`, and add an explicit leaf-symlink check (e.g. `os.path.islink` / `O_NOFOLLOW`-style guard) on the write and db-open leaves so a symlinked leaf is rejected with `PATH_ESCAPE` before any write/open.
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_path_safety.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/inventory/store.py extensions/data-migration/engine/tests/test_inventory_path_safety.py
git commit -m "feat(migration-inventory): enforce path safety on all four store paths"
```

### Task 7: CLI shim (import/flush/read) [specialist: none]
**Depends on:** Task 5

**Charter capability:** Inventory store (structured JSON CLI; uniform exit codes; --dry-run)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/inventory/__main__.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_store.py` (add CLI invocation cases)

**Tests:** `extensions/data-migration/engine/tests/test_inventory_store.py`

**Context to load:**
- `extensions/data-migration/engine/phase_ready.py` (argparse + `main()` error→exit-code mapping)
- Task 5 `inventory/store.py`

- [ ] **Write failing test** — (a) `main(["import", "--project-root", str(tmp), "--store-dir", "inventory"])` exits 0 and prints a JSON summary on stdout; (b) a `PATH_ESCAPE`/`DUPLICATE_ENTITY_ID` condition exits 2 with `CODE:message` on stderr and no partial stdout; (c) `--dry-run` writes nothing.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_store.py`. Expected: FAIL — `No module named 'inventory.__main__'`.
- [ ] **Implement** — `inventory/__main__.py`: argparse subcommands `import`/`flush`/`read`, flags `--project-root`/`--store-dir`/`--dry-run`; `run()` builds an `InventoryStore`, performs the verb, prints the JSON summary; `main()` maps `StoreError`/`PathEscape` to `print(str(exc), file=sys.stderr); return exc.exit_code` (mirroring `phase_ready.main`).
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_store.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/inventory/__main__.py extensions/data-migration/engine/tests/test_inventory_store.py
git commit -m "feat(migration-inventory): add inventory store CLI shim"
```

### Task 8: Fixture-target round-trip + sync test [specialist: none]
**Depends on:** Task 5

**Charter capability:** Inventory store (Testability / fixture-target)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Test: `extensions/data-migration/engine/tests/test_inventory_fixture_target.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_fixture_target.py`

**Context to load:**
- `extensions/data-migration/engine/tests/test_frontier_fixture_target.py` (fixture wiring pattern + entity ids)
- `fixtures/adev-migrations-eval/` (canonical entities)
- Task 5 `inventory/store.py`

- [ ] **Write failing test** — Seed `inventory.jsonl` from the `adev-migrations-eval` fixture entity set (the staging `ingestion_pipeline:*` entities + `transformation_pipeline:order_summary` with its upstreams), then assert: import builds the DB, `read()` returns the records with correct `upstreams`, a `flush()` reproduces byte-identical JSONL, and the dependency edges match the fixture topology. Skip gracefully if the submodule is absent.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_fixture_target.py`. Expected: FAIL (test asserts behavior before all store pieces are wired, or import error if run early).
- [ ] **Implement** — Author the fixture-target test using the established `REPO_ROOT`/fixture-path resolution from `test_frontier_fixture_target.py`; no production code change expected beyond what Tasks 1-5 deliver.
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_fixture_target.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/tests/test_inventory_fixture_target.py
git commit -m "test(migration-inventory): round-trip + sync against adev-migrations-eval fixture"
```

### Task 9: .gitignore derived-index entries [specialist: none]

**Charter capability:** Inventory store (derived index is gitignored)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `.gitignore`
- Test: `extensions/data-migration/engine/tests/test_inventory_store.py` (assert ignore patterns present)

**Tests:** `extensions/data-migration/engine/tests/test_inventory_store.py`

**Context to load:**
- `.gitignore` (full)

- [ ] **Write failing test** — Assert `.gitignore` at repo root contains entries that ignore `inventory.db`, `inventory.db-wal`, and `inventory.db-shm` (read the file and check the patterns match the default store-dir layout, e.g. `inventory/inventory.db*` or equivalent).
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_store.py`. Expected: FAIL — patterns absent.
- [ ] **Implement** — Add a `# Inventory store (derived SQLite index)` block to `.gitignore` ignoring `inventory.db`, `inventory.db-wal`, `inventory.db-shm` (and the nested `inventory/inventory.db*` form for the default store dir).
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_store.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add .gitignore extensions/data-migration/engine/tests/test_inventory_store.py
git commit -m "chore(migration-inventory): gitignore derived inventory.db index"
```

### Task Ordering Notes

Tasks are ordered foundation-first: error codes (1) → record/serializer (2) → the two storage halves (3 jsonl, 4 db) → the sync facade that composes them (5) → hardening/surface/verification (6 path-safety, 7 CLI, 8 fixture-target) → repo hygiene (9). The spec's deferred **engine-read-realignment** and **`EntityRecord.metadata`** approval gates are intentionally NOT touched: Task 2 uses a store-local `StoreRecord` rather than mutating `backends.EntityRecord`, and no task rewires `migration-engine`'s `EntitySource` topology reads.

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/engine/`)
- Lint passes: `ruff check .`
- No type-check gate is configured for this repo (constitution Quality Gates list only `pytest -q` and `ruff check .`).
- All acceptance criteria from the spec satisfied:
  - Every behavior has at least one automated test
  - Re-flushing unchanged data is byte-identical (Task 5)
  - `import`/`flush` are verified no-ops on unchanged hash (Task 5)
  - Deleted `inventory.db` rebuilt on next read (Task 5)
  - JSONL change auto-imported on next read (Task 5)
  - Path-escape attempts fail `PATH_ESCAPE` writing nothing (Task 6)
  - Duplicate/malformed records fail visibly with named error + offending id/line (Tasks 2, 3, 5)
  - At least one acceptance check runs against the `adev-migrations-eval` fixture (Task 8)
  - `.gitignore` ignores `inventory.db`/`-wal`/`-shm` (Task 9)
- No constitutional violations: the approval-gated cross-module changes (engine-read-realignment, `EntityRecord.metadata`) are explicitly deferred and not implemented in this plan.

