# Implementation Plan: migrate-bootstrap writes the inventory store

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-skills/charter.md
> **Spec:** .context-index/specs/features/migration-skills/bootstrap-writes-inventory-store.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-23)
> **Platform:** Python 3.11+, stdlib-first (no new deps), pytest

**Goal:** Wire `migrate-bootstrap` to persist the carried entities into the `engine/inventory` store (JSONL truth + derived DB) as the source of truth, before the task-backend registration (now a downstream projection).

**Architecture:** A new subset-safe `InventoryStore.upsert(records)` entrypoint owns the read-existing → merge-carried-by-id → write step entirely inside the inventory module (`store.py` is allowlisted; bootstrap never touches `inventory.jsonl`/`inventory.db` directly, so the access-surface guard stays green). `run_bootstrap` gains a store stage that maps the assembled inventory dicts (plus enumerate-supplied `metadata`) to `StoreRecord`s and calls `upsert` before `register`. The store write honors `--dry-run` (dry-run-mode store, no-op) and is byte-stable idempotent via the store's existing atomic JSONL writer. The bootstrap JSON summary gains a `store` block (created/updated/unchanged/dangling counts). Fixture-target acceptance runs against the vendored `adev-migrations-eval` tree.

---

## File Structure

**Create:**
- (none — all work extends existing modules)

**Modify:**
- `extensions/data-migration/engine/inventory/store.py` — add subset-safe `InventoryStore.upsert(records)` (read existing via `read()`, merge carried by id, dedupe carried-over-existing before the duplicate guard, write via existing `write()`; returns created/updated/unchanged/dangling summary)
- `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py` — add a store stage to `run_bootstrap` (map assembled inventory dicts + `metadata` → `StoreRecord`, call `store.upsert` BEFORE `register`); thread store config + `--dry-run`; add a `store` block to the JSON summary; carry `EntityRecord.metadata` through `write_inventory`
- `extensions/data-migration/skills/migrate-bootstrap/bootstrap_cli.py` — resolve the store dir from config (default `inventory/`), construct the `InventoryStore` (dry-run-aware), pass it into `run_bootstrap`

**Modify (tests):**
- `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py` — store upsert/store-stage unit tests
- `extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py` — fixture-target store assertions
- `extensions/data-migration/engine/inventory/` test suite (sibling of store.py) — `upsert` unit tests (idempotency, subset-safety, dedupe-before-duplicate-guard)

**Reference (read, do not modify):**
- `extensions/data-migration/engine/inventory/record.py` — `StoreRecord`, `to_canonical_jsonl`, id/metadata validation (the canonical record shape)
- `extensions/data-migration/engine/inventory/errors.py` — `StoreError`, `DUPLICATE_ENTITY_ID`, `INVALID_ENTITY_ID`, `PATH_ESCAPE` (named codes the store raises)
- `extensions/data-migration/engine/backends/types.py:54` — `EntityRecord` (already carries `metadata`, default `{}`)
- `extensions/data-migration/skills/migrate-bootstrap/tests/conftest.py` — sys.path wiring for the skill suite
- `extensions/data-migration/skills/migrate-bootstrap/tests/fixtures/eval_charter_config.py` — fake enumerate/lineage drivers over the vendored tree

---

## Context Packets

### Task 1 Context (store upsert API)
- Spec: `.context-index/specs/features/migration-skills/bootstrap-writes-inventory-store.spec.md` (Behavioral Contract paras 1-3; Behaviors 1-3; Error Cases rows 2-4)
- Charter: `.context-index/specs/features/migration-skills/charter.md` (capability: `Bootstrap writes inventory store`)
- Source files: `extensions/data-migration/engine/inventory/store.py` (full — extend in place), `extensions/data-migration/engine/inventory/record.py` (StoreRecord + to_canonical_jsonl + validate_id), `extensions/data-migration/engine/inventory/errors.py` (StoreError + named codes)
- Constitution: Principle 2 (disk is truth), Single-writer rule, Principle 6 (fail visibly)

### Task 2 Context (bootstrap store stage)
- Spec: same spec (Behavioral Contract para 4; Behaviors 1, 4-6; Postconditions)
- Source files: `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py` (full — `write_inventory`, `register`, `run_bootstrap`), `extensions/data-migration/engine/backends/types.py:54` (EntityRecord.metadata), `extensions/data-migration/engine/inventory/store.py` (the new `upsert` API from Task 1)
- Constitution: Principle 1 (delegation-only; store stage calls the store API, never re-implements it), Principle 3 (store outranks backend projection)

### Task 3 Context (summary + CLI wiring)
- Spec: same spec (Behavioral Contract para 4 last sentence; AC 7; `--dry-run`)
- Source files: `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py` (summary dict in `run_bootstrap`), `extensions/data-migration/skills/migrate-bootstrap/bootstrap_cli.py` (full — arg parsing + run wiring)

### Task 4 Context (tests incl. fixture-target)
- Spec: same spec (all Acceptance Criteria, esp. AC 8 fixture-target)
- Source files: `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`, `extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py`, `extensions/data-migration/skills/migrate-bootstrap/tests/fixtures/eval_charter_config.py`, the inventory store test suite
- Constitution: quality gates (`pytest -q`, `ruff check .`)

---

## Parallelization

- Group A (sequential): Task 1 → Task 2 → Task 3 (each builds on the prior: store API, then the stage that calls it, then summary/CLI wiring)
- Group B (sequential, after A): Task 4 (integration/fixture tests over the wired pipeline)

Note: each task is internally TDD (its own failing test first); the inter-task ordering above is the dependency order, not a deferral of tests.

---

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Subset-safe `InventoryStore.upsert(records)` | medium | unit | — | 0 create, 1 modify (+1 test) |
| 2 | Bootstrap store stage (upsert before register) | medium | unit | Task 1 | 0 create, 1 modify (+1 test) |
| 3 | Store summary block + CLI store-config wiring | small | unit | Task 2 | 0 create, 2 modify (+1 test) |
| 4 | Fixture-target + acceptance tests | medium | unit | Task 3 | 0 create, 2 modify |

---

## Task Structure

### Task 1: Subset-safe `InventoryStore.upsert(records)` [specialist: none]

**Charter capability:** Bootstrap writes inventory store
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/inventory/store.py` (add `upsert` method to `InventoryStore`)
- Test: `extensions/data-migration/engine/tests/test_inventory_store.py` (add `upsert` cases)

**Tests:** `extensions/data-migration/engine/tests/test_inventory_store.py`

**Context to load:**
- `extensions/data-migration/engine/inventory/store.py` (existing `read`/`write`/`_detect_duplicates`/`_dangling_upstreams`)
- `extensions/data-migration/engine/inventory/record.py` (`StoreRecord`, `to_canonical_jsonl`)
- Spec Behavioral Contract paras 1-3; Error Cases rows 2-4

- [ ] **Write failing test**

Add `upsert` unit cases:
- **subset-safety:** seed the store with `{A, B}`; `upsert([B', C])`; assert the store now holds `{A, B', C}` — `A` untouched, `B` replaced wholesale by `B'` (its old upstreams gone), `C` created.
- **carried-over-existing dedupe:** `upsert([X])` over a store already holding `X` succeeds as an `updated` (NOT `DUPLICATE_ENTITY_ID`).
- **duplicate WITHIN carried set:** `upsert([X, X])` raises `StoreError(DUPLICATE_ENTITY_ID)` naming `X`.
- **idempotency:** `upsert(recs)` twice over unchanged inputs leaves byte-stable JSONL and reports the second run as all `unchanged`.
- **summary counts:** `upsert` returns `{created, updated, unchanged, dangling_upstreams, dangling_upstream_count}`.

- [ ] **Verify test fails**

Run: `pytest -q <inventory store test module>`
Expected: FAIL — `InventoryStore has no attribute 'upsert'`.

- [ ] **Implement**

Add `upsert(self, records: List[StoreRecord]) -> Dict[str, object]` to `InventoryStore`:
- Detect duplicates WITHIN the carried set first (`_detect_duplicates(records)` → `DUPLICATE_ENTITY_ID` naming the id) — the carried set must be internally unique before any merge.
- Read existing records via `self.read()` (existing entrypoint; rebuilds DB from JSONL if stale). On a fresh/empty store, `read()` yields `[]`.
- Merge by id: build `existing_by_id`, overlay carried-by-id (carried replaces existing wholesale; this is the dedupe-carried-over-existing step that makes a re-bootstrap a normal update, NOT a duplicate). Compute `created` (carried id absent from existing), `updated` (carried id present AND record changed), `unchanged` (carried id present AND record byte-identical). Compare via `to_canonical_json` per record so "changed" is byte-exact.
- Merged set = existing entries whose id is NOT in the carried set (preserved untouched) + the carried records. This preserves non-carried entities (`--limit`/`--pipelines` never drops the rest).
- Write the merged set via the existing `self.write(merged)` (validates ids/metadata, lands DB, flushes canonical JSONL atomically). `write` already re-runs `_detect_duplicates` over the full merged set — that is fine because the merge already deduped carried-over-existing by id, so no false `DUPLICATE_ENTITY_ID`.
- Honor `--dry-run`: when `self.dry_run`, compute the counts (so the summary reports intended writes) but do NOT write — delegate to `self.write` which already no-ops on `dry_run`.
- Compute dangling upstreams over the merged set via `_dangling_upstreams`.
- Return `{"operation": "upsert", "dry_run": self.dry_run, "created": [...ids], "updated": [...ids], "unchanged": [...ids], "dangling_upstreams": [...], "dangling_upstream_count": N}` (id lists sorted for determinism; the bootstrap summary can take counts or lists).

Keep the read-merge-write entirely inside `store.py` (allowlisted) — bootstrap will call only `upsert`.

- [ ] **Verify test passes**

Run: `pytest -q <inventory store test module>`
Expected: PASS

- [ ] **Commit**

Branch (if not already created): `feat/migration-skills/bootstrap-writes-inventory-store`

```bash
git add extensions/data-migration/engine/inventory/store.py <inventory store test module>
git commit -m "feat(migration-engine): add subset-safe InventoryStore.upsert"
```

---

### Task 2: Bootstrap store stage (upsert before register) [specialist: none]

**Charter capability:** Bootstrap writes inventory store
**Depends on:** Task 1
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py` (`write_inventory` to carry `metadata`; `run_bootstrap` to add the store stage before `register`)
- Test: `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Tests:** `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Context to load:**
- `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py` (`write_inventory`, `register`, `run_bootstrap`)
- `extensions/data-migration/engine/inventory/store.py` (the `upsert` API from Task 1)
- `extensions/data-migration/engine/backends/types.py:54` (`EntityRecord.metadata`, default `{}`)
- Spec Behavioral Contract para 4; Behaviors 1, 4-6

- [ ] **Write failing test**

In `test_bootstrap.py`, add:
- **store-before-backend ordering:** inject a fake store and a fake registrar that both record their call order; assert the store's `upsert` is invoked BEFORE the registrar's `register_entities`.
- **metadata pass-through:** an enumerate driver that supplies `EntityRecord(metadata={"k": "v"})`; assert the `StoreRecord` upserted carries `metadata == {"k": "v"}`; an entity with no metadata gets `{}`.
- **store-write-failure short-circuits registration:** a fake store whose `upsert` raises `StoreError(PATH_ESCAPE)`; assert `run_bootstrap` propagates it (exit-coded) and the registrar is NEVER called.
- **upstreams carried:** the `StoreRecord.upstreams` equal `lineage.upstreams_by_id[id]` (lineage-no-longer-returns-an-upstream drops it on re-upsert — covered by Task 1's wholesale-replace, asserted here at the mapping layer).

Use dependency injection: thread the store into `run_bootstrap` as an injected object (mirror the existing `registrar` injection) so the unit test passes a fake; the CLI (Task 3) constructs the real `InventoryStore`.

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`
Expected: FAIL — `run_bootstrap` has no store parameter / does not call `upsert`.

- [ ] **Implement**

- Extend `write_inventory` to include `metadata`: each assembled dict gains `"metadata": dict(getattr(entity, "metadata", {}) or {})` (pass-through of the enumerate `EntityRecord`'s metadata, defaulting `{}`).
- Add a `store` parameter to `run_bootstrap` (an object exposing `upsert(records)`; injected like `registrar`). After `write_inventory` / `detect_dangling` and BEFORE the `register` call:
  - Map each assembled inventory dict to a `StoreRecord(id, entity_type, upstreams, metadata)`.
  - Call `store_summary = store.upsert(store_records)`. A raised `StoreError` propagates (do NOT catch) so bootstrap fails fast before registration (Behaviors 5).
- Keep the `register` call exactly where it is, AFTER the successful store upsert (Principle 3: store outranks the projection).
- Make `store` optional-but-required-in-practice: if the spec/charter requires the store always, keep it a required keyword to avoid a silent no-store path; the fixture/unit tests and the CLI always supply one. (Confirm against existing `run_bootstrap` callers — update them to pass a store or a dry-run store.)

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/skills/migrate-bootstrap/bootstrap.py extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py
git commit -m "feat(migration-skills): upsert inventory store before backend register"
```

---

### Task 3: Store summary block + CLI store-config wiring [specialist: none]

**Charter capability:** Bootstrap writes inventory store
**Depends on:** Task 2
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py` (add the `store` block to the `run_bootstrap` summary)
- Modify: `extensions/data-migration/skills/migrate-bootstrap/bootstrap_cli.py` (resolve store dir from config, construct `InventoryStore` dry-run-aware, pass into `run_bootstrap`)
- Test: `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py` and `tests/test_bootstrap_cli.py`

**Tests:** `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`, `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap_cli.py`

**Context to load:**
- `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py` (summary dict)
- `extensions/data-migration/skills/migrate-bootstrap/bootstrap_cli.py` (`load_charter_bootstrap_config`, `main`, `_parse_args`)
- `extensions/data-migration/engine/inventory/store.py` (`InventoryStore.__init__(project_root, store_dir, dry_run=...)`)
- Spec AC 7; `--dry-run`

- [ ] **Write failing test**

- **summary block:** `run_bootstrap` summary includes a `store` key whose value is `{created, updated, unchanged, dangling}` (counts) sourced from the Task-1 upsert summary.
- **CLI dry-run no-op:** running `bootstrap_cli.main([... "--dry-run"])` constructs the store in dry-run mode and writes nothing to disk (assert no `inventory.jsonl` created); summary `dry_run: true` and the `store` block reports intended writes.
- **CLI store-dir from config:** a `bootstrap:` block (or default `inventory/`) resolves the store dir as a project-root descendant; the store is created under that dir on a non-dry run.

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap_cli.py`
Expected: FAIL — no `store` block in summary / CLI does not construct a store.

- [ ] **Implement**

- In `run_bootstrap`, add `"store": {"created": len(store_summary["created"]), "updated": len(...), "unchanged": len(...), "dangling": store_summary["dangling_upstream_count"]}` to the returned summary (counts; reuse `_sanitize` if any id strings are surfaced).
- In `bootstrap_cli.py`:
  - Read an optional `store_dir` from the charter `bootstrap:` block (default `"inventory"`); keep it config-driven (Principle 3, no hardcoded vendor path).
  - Construct `InventoryStore(project_root=args.project_root, store_dir=<resolved>, dry_run=args.dry_run)` — path-safety is enforced inside the store (no pre-validation in CLI prose).
  - Pass `store=<the store>` into `bootstrap.run_bootstrap(...)`.
  - A `StoreError` raised through `run_bootstrap` is a `BootstrapError`? It is NOT (it is `inventory.errors.StoreError`) — catch `StoreError` in `main` alongside `BootstrapError`, print `str(err)`, return `err.exit_code`, so a path-escape/invalid-id surfaces with exit 2 and registration never runs.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap_cli.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/skills/migrate-bootstrap/bootstrap.py extensions/data-migration/skills/migrate-bootstrap/bootstrap_cli.py extensions/data-migration/skills/migrate-bootstrap/tests/
git commit -m "feat(migration-skills): add store summary block and CLI store wiring"
```

---

### Task 4: Fixture-target + acceptance tests [specialist: none]

**Charter capability:** Bootstrap writes inventory store
**Depends on:** Task 3
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py` (assert the store is populated)
- Modify: `extensions/data-migration/skills/migrate-bootstrap/tests/fixtures/eval_charter_config.py` (only if a store dir / tmp-path wiring is needed for the fixture run)

**Tests:** `extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py`

**Context to load:**
- `extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py` (existing fixture-target test)
- `extensions/data-migration/skills/migrate-bootstrap/tests/fixtures/eval_charter_config.py` (fake drivers over the vendored tree)
- Spec AC 1-3, AC 8

- [ ] **Write failing test**

Extend the fixture-target acceptance (against `adev-migrations-eval`):
- **full-run populates the store:** run `run_bootstrap` with a real `InventoryStore` rooted at a `tmp_path`; assert `inventory.jsonl` holds all four `transformation_pipeline:*` entities (canonical) and the store summary reports them `created`.
- **subset-safety:** seed the store with the full set, then re-run with `--limit`/`pipelines` to carry a subset; assert the carried entities are updated and the rest are preserved in `inventory.jsonl`.
- **idempotency:** a second full `run_bootstrap` over the same store leaves byte-identical `inventory.jsonl` and the store summary reports all `unchanged`.
- **store-before-backend:** the store is populated even though the fixture uses a `FakeBackend`; the existing entity/edge/idempotency backend assertions still pass.

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py`
Expected: FAIL — fixture-target run does not yet thread a store / store assertions unmet.

- [ ] **Implement**

- Update the fixture-target test calls to `run_bootstrap` to pass a real `InventoryStore(project_root=tmp_path, store_dir="inventory")`.
- Add the store assertions above. Read `inventory.jsonl` bytes for the idempotency/byte-stable check (the store's atomic writer guarantees stability).
- If `eval_charter_config` needs a store-dir hint, add an optional one (default `inventory/`); otherwise leave the fixture drivers untouched.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/skills/migrate-bootstrap/tests/
git commit -m "test(migration-skills): fixture-target asserts inventory store population"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q`
- Lint passes: `ruff check .`
- All acceptance criteria from the spec satisfied:
  - Full run writes all carried entities to `inventory.jsonl` + DB (AC 1, Task 4)
  - Subset run upserts only carried, preserves the rest (AC 2, Tasks 1 + 4)
  - Re-run is idempotent / byte-stable / all `unchanged` (AC 3, Tasks 1 + 4)
  - `--dry-run` writes nothing, reports intended writes (AC 4, Task 3)
  - Store write precedes backend registration; registration otherwise unchanged (AC 5, Task 2)
  - Bootstrap mutates the store only via `InventoryStore` API; access-surface guard green (AC 6, Tasks 1-2 — `extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py` must stay green)
  - Summary includes a `store` block with created/updated/unchanged/dangling (AC 7, Task 3)
  - At least one acceptance check runs against `adev-migrations-eval`; gates pass (AC 8, Task 4)
