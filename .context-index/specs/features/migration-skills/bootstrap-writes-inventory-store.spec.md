---
charter: migration-skills
status: implemented
kind: behavioral
milestone: v1
created: 2026-06-23
updated: 2026-06-23
revision: 2
charter-revision: 6
source-manifest:
  sha: "06077d9"
  files:
    - extensions/data-migration/engine/inventory/store.py
    - extensions/data-migration/engine/tests/test_inventory_store.py
    - extensions/data-migration/skills/migrate-bootstrap/bootstrap.py
    - extensions/data-migration/skills/migrate-bootstrap/bootstrap_cli.py
    - extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py
    - extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap_cli.py
    - extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py
  computed-at: "2026-06-23T17:24:53.587Z"
---

# Live Spec: migrate-bootstrap writes the inventory store

Follow-up to the migration-inventory v1 build. Today `migrate-bootstrap` runs
enumerate → lineage → `write_inventory` (assembles plain dicts) → `register`
(task-backend `EntityRegistrar`). The assembled inventory has no durable home of
its own — the only persistence is the task backend. This spec wires bootstrap to
persist the carried entities into the **inventory store** (`engine/inventory`,
JSONL truth + derived SQLite index) as the **source of truth**, with the
task-backend registration demoted to a **downstream projection**. This is the
prerequisite for the engine read-realignment follow-up (the engine can only read
topology from the store once bootstrap populates it).

## Behavioral Contract

After assembling the inventory/topology records, `run_bootstrap` **upserts** the
carried entities (`id`, `entity_type`, `upstreams`, `metadata`) into the
`InventoryStore` via its single-writer `write`/upsert API — canonical JSONL +
derived DB — **before** registering into the task backend. The upsert is
subset-safe: a carried entity's record (`entity_type`, `upstreams`, `metadata`) is
**replaced wholesale** by the new value (upserted by id — so upstreams the lineage
driver no longer returns are dropped for that entity), while entities **outside**
the carried id-set are preserved untouched (so `--limit` / `--pipelines` never drop
the rest of the store).

The upsert is a single `InventoryStore` entrypoint: the read-existing → merge-carried
→ write step lives **inside** the inventory module (`store.py` is allowlisted);
bootstrap calls only `upsert(records)` and never reads `inventory.jsonl`/`inventory.db`
itself (access-surface guard stays green). The merge de-dupes carried-over-existing by
id **before** the store's duplicate guard runs, so re-bootstrapping an existing entity
is a normal update, not a `DUPLICATE_ENTITY_ID`.

`metadata` is a **pass-through** of whatever the enumerate driver supplies on its
`EntityRecord` (defaulting to `{}` when absent — bootstrap synthesizes no metadata in
v1). The store write is idempotent (byte-stable JSONL on unchanged inputs, via the
store's atomic JSONL writer) and honors `--dry-run` (store opened in dry-run mode;
nothing written). Task-backend registration still runs afterward as a projection — its
behavior is unchanged. The store location comes from config (default `inventory/`),
path-safety enforced by the store. The bootstrap JSON summary gains a `store` block
(created/updated/unchanged counts + dangling upstreams).

## System Constitution Reference

- **Principle 2 — Disk is truth.** Bootstrap now writes the inventory store as the
  durable source of truth; re-runs are idempotent.
- **Principle 3 — Inventory is the system of record; backend is downstream.** The
  store write precedes and outranks the task-backend projection.
- **Single-writer rule.** Bootstrap mutates the store ONLY through the
  `InventoryStore` API (it does not touch JSONL/DB directly — respects the
  access-surface guard).
- **Principle 6 — Fail visibly.** Store-write faults (path escape, invalid id,
  duplicate) propagate as named errors; dangling upstreams are counted in the summary.

## Actionable Task Map

| Task | Description | Complexity |
|------|-------------|------------|
| Store upsert API | Add subset-safe `upsert(records)` to `InventoryStore` (read existing → merge carried by id → write); merge + dedupe live INSIDE the module (store.py allowlisted); preserves non-carried entities | M |
| Bootstrap store stage | Map assembled inventory dicts → `StoreRecord`; call the store upsert before `register`; thread store config + `--dry-run` | M |
| Summary + reporting | Add a `store` block (created/updated/unchanged/dangling) to the bootstrap JSON summary | S |
| Tests | Upsert idempotency + subset-safety; dry-run writes nothing; store-before-backend ordering; fixture-target via adev-migrations-eval | M |

## Visual Expectations

None — CLI/library behavior change.

## Acceptance Criteria

- [ ] A full bootstrap run writes all carried entities to `inventory.jsonl` (canonical) + DB.
- [ ] A subset run (`--limit`/`--pipelines`) upserts only the carried entities and preserves the rest.
- [ ] Re-running over unchanged inputs is idempotent (byte-stable JSONL; store reports all `unchanged`).
- [ ] `--dry-run` writes nothing to the store and reports intended writes.
- [ ] The store write occurs before task-backend registration; registration behavior is otherwise unchanged.
- [ ] Bootstrap mutates the store only via the `InventoryStore` API (access-surface guard stays green).
- [ ] The bootstrap JSON summary includes a `store` block with created/updated/unchanged/dangling counts.
- [ ] At least one acceptance check runs against the `adev-migrations-eval` fixture; quality gates pass.

## Preconditions

- The `engine/inventory` store package is available (migration-inventory v1).
- A store location is resolvable (config, default `inventory/`, repo-root descendant).

## Behaviors

- **When** `run_bootstrap` runs without `--dry-run`, **then** it upserts the carried entities
  (`id`/`entity_type`/`upstreams`/`metadata`) into the `InventoryStore` (JSONL + DB) before
  registering into the task backend.
- **When** a subset is carried (`--limit`/`--pipelines`), **then** only those entities are
  upserted and entities outside the subset already in the store are preserved.
- **When** bootstrap re-runs over unchanged inputs, **then** the store write is idempotent
  (byte-stable JSONL; summary reports `unchanged`).
- **When** `--dry-run` is set, **then** the store is opened in dry-run mode and nothing is
  written, but the summary reports what would be written.
- **When** the store write fails (path escape / invalid id / duplicate), **then** bootstrap
  fails fast with the store's named error and does not proceed to registration.
- **When** the store write succeeds, **then** task-backend registration runs as before (a
  downstream projection).

## Postconditions

- `inventory.jsonl` (+ DB) holds the carried entities, canonical and idempotent.
- The task backend reflects the same entities as a projection; the store is the source of truth.
- The bootstrap summary surfaces the store-write outcome and any dangling upstreams.

## Error Cases

| Condition | Expected behavior | Exit code |
|-----------|-------------------|-----------|
| Store path escapes repo root | propagate `PATH_ESCAPE`; nothing written; no registration | 2 |
| Carried entity id invalid | propagate `INVALID_ENTITY_ID`; fail fast | 2 |
| Duplicate id WITHIN the carried set | propagate `DUPLICATE_ENTITY_ID`; fail fast (carried-vs-existing overlap is a normal upsert, not an error) | 2 |
| Store write fails mid-flush | relies on the store's atomic JSONL writer (temp + rename) — prior JSONL stays intact; bootstrap reports failure | 2 |
| `--dry-run` | store + backend both no-op; intended writes reported | 0 |
