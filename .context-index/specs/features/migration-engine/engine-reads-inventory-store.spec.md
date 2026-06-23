---
charter: migration-engine
status: implemented
kind: behavioral
milestone: v1
created: 2026-06-23
updated: 2026-06-23
revision: 2
charter-revision: 6
source-manifest:
  sha: "14a53e5"
  files:
    - extensions/data-migration/engine/backend_projection.py
    - extensions/data-migration/engine/inventory/source.py
    - extensions/data-migration/engine/phase_blocked.py
    - extensions/data-migration/engine/phase_ready.py
    - extensions/data-migration/engine/project_status.py
    - extensions/data-migration/engine/tests/test_backend_projection.py
    - extensions/data-migration/engine/tests/test_inventory_source.py
    - extensions/data-migration/engine/tests/test_phase_blocked.py
    - extensions/data-migration/engine/tests/test_phase_ready.py
    - extensions/data-migration/engine/tests/test_project_status_cli.py
    - extensions/data-migration/engine/tests/test_store_topology_fixture_target.py
  computed-at: "2026-06-23T18:00:08.220Z"
---

# Live Spec: Engine reads topology from the inventory store

The deferred approval-gate follow-up from the migration-inventory build. Today the
engine reads its entity set + declared upstreams through the **task-backend**
`EntitySource` (`dependency_graph.load_entities(source)`), then derives edges and
computes the frontier. With the inventory store now the system of record for
topology + metadata (and bootstrap populating it), the engine must source topology
from the **inventory store** instead — making the store the single source of truth
end to end. The task backend is demoted to a pure **projection sink** (`StatusSink`):
the engine projects inventory truth *to* it, never reads topology *from* it.

This is low blast radius by design: `load_entities`/`compute_ready`/`compute_blocked`
and every engine CLI already take an injectable `EntitySource`, so the realignment is
a new store-backed `EntitySource` implementation plus switching the CLIs' default
source — the core graph/frontier algorithms are unchanged.

## Behavioral Contract

A new `InventoryStoreSource` implements the `backends.roles.EntitySource` protocol,
backed by `InventoryStore.read()`. It lives in the inventory module (e.g.
`inventory/source.py`) and routes all store access **through the `InventoryStore` API**,
so the access-surface guard's two-condition matcher (artifact-filename literal beside an
access token) never fires — no allowlist change is needed, and the new file is **not**
added to the guard's `_ALLOWLIST`. It maps each `StoreRecord` → `backends.EntityRecord`
(`id`, `entity_type`, `upstreams`, `metadata`). The engine CLIs that read topology —
`phase_ready`, `phase_blocked`, `phase_backlog`, `project_status` — construct an
`InventoryStoreSource` (from a `--store-dir` flag defaulting to `inventory/`) as their
entity/topology source. `dependency_graph` and the compute functions are unchanged (they
consume the `EntitySource` protocol). Note: `InventoryStore.read()` triggers an
import-if-stale that may rebuild `inventory.db` from the JSONL — so a read-only frontier
CLI can refresh the derived index as a side effect (internal to the store, consistent
with its single-writer design).

**`backend_projection` uses two distinct sources.** The *desired* set
(`derive_desired_status`/`derive_desired_edges`) reads from the inventory store
(`InventoryStoreSource`); the *current* view (`_current_status`/`_current_edges`) MUST
keep reading the **task backend** so the idempotency diff compares store-truth against
backend-present-state (projecting store → backend). The single `source` parameter splits
into `desired_source` (store) + `current_source` (backend); projecting still writes via
`StatusSink`. Phase/lifecycle reads (`current_phase` from the JSONL log) and the phase
contract are unchanged. When the inventory store is absent/empty, the entity set is empty
and the frontier is empty (reported, exit 0) — not an error.

## System Constitution Reference

- **Principle 2 — Disk is truth.** Topology is read from the inventory store every call;
  no engine-private state.
- **Principle 3 — Inventory is the system of record; backend is downstream.** The engine
  reads topology from the store and only *projects* to the task backend.
- **Single-writer / access-surface.** The engine reads the store ONLY via the
  `InventoryStore` API (through `InventoryStoreSource`, inside the allowlisted module) —
  never opening `inventory.jsonl`/`inventory.db` directly; the guard stays green.
- **Principle 6 — Fail visibly.** Store-read faults propagate as named errors; an
  empty/absent store yields an empty (reported) frontier, never a silent crash.

## Actionable Task Map

| Task | Description | Complexity |
|------|-------------|------------|
| `InventoryStoreSource` | EntitySource impl in the inventory module wrapping `InventoryStore.read()`; map `StoreRecord` → `EntityRecord` | M |
| Switch engine CLIs | `phase_ready`/`phase_blocked`/`phase_backlog`/`project_status` use the store source for topology via a `--store-dir` flag (default `inventory/`); source still injectable for tests | M |
| Realign `backend_projection` | Split into `desired_source` (inventory store) + `current_source` (task backend); diff store-truth vs backend-present; still project via `StatusSink` | M |
| Test migration | Update engine tests to seed an inventory store (or inject the store source); keep fakes where the source is injected | M |
| Fixture-target | Frontier/projection over `adev-migrations-eval` entities read from the store | M |

## Visual Expectations

None — engine CLI behavior change.

## Acceptance Criteria

- [ ] `InventoryStoreSource` satisfies the `EntitySource` protocol (`isinstance` check) and maps `StoreRecord`→`EntityRecord` correctly (id/entity_type/upstreams/metadata).
- [ ] `phase_ready`/`phase_blocked`/`phase_backlog`/`project_status` compute over entities read from the inventory store.
- [ ] `backend_projection` derives its *desired* set from the inventory store and reads its *current* view from the task backend (two sources), still projecting via `StatusSink` (diff semantics intact).
- [ ] `InventoryStoreSource`'s file is NOT added to the access-surface guard `_ALLOWLIST` (it stays green by routing through the `InventoryStore` API).
- [ ] An empty/absent store yields an empty frontier, reported, exit 0 (not an error).
- [ ] The engine reads the store only via the `InventoryStore` API; the access-surface guard stays green.
- [ ] Core algorithms (`derive_edges`/`detect_cycle`/`compute_ready`/`compute_blocked`) are unchanged.
- [ ] At least one acceptance check runs the frontier against the `adev-migrations-eval` fixture's store; quality gates pass.

## Preconditions

- The `engine/inventory` store package is available and (in practice) populated by bootstrap.
- A store location is resolvable (config, default `inventory/`, repo-root descendant).

## Behaviors

- **When** an engine topology CLI runs, **then** it reads the entity set + upstreams from the
  inventory store via `InventoryStoreSource`, not the task-backend `EntitySource`.
- **When** `InventoryStoreSource.list_entities()` is called, **then** it returns one
  `EntityRecord` per store record with `id`/`entity_type`/`upstreams`/`metadata` mapped.
- **When** `backend_projection` runs, **then** the desired status/edges derive from the inventory
  store and are projected to the task backend via `StatusSink` (unchanged projection semantics).
- **When** the inventory store is absent or empty, **then** the frontier is empty and reported
  (exit 0), not an error.
- **When** the store read fails (path escape / malformed), **then** it surfaces through
  `load_entities` as `ENTITY_SOURCE_UNAVAILABLE` (exit 2), with the underlying store cause in
  the message.
- **When** the source is injected in a test, **then** the engine uses the injected source (the
  protocol seam is preserved for testability).

## Postconditions

- The engine's topology is a function of the inventory store; the task backend is downstream-only.
- Core graph/frontier algorithms are byte-for-byte unchanged; only the source wiring changed.

## Error Cases

| Condition | Expected behavior | Exit code |
|-----------|-------------------|-----------|
| Inventory store absent / empty | empty frontier, reported | 0 |
| Store read malformed / path escape | surfaces through `load_entities` as `ENTITY_SOURCE_UNAVAILABLE` (the engine's existing source-error wrapper; underlying store cause preserved in the message) | 2 |
| Dependency cycle in store topology | `DEPENDENCY_CYCLE` with bounded members (unchanged) | 2 |
