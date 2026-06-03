# Live Spec: Backend Interfaces — roles, data shapes, resolution, fake adapter, conformance suite

<!-- Live Spec within the task-backends charter.
     Parent Charter: .context-index/specs/features/task-backends/charter.md -->

---
charter: task-backends
kind: behavioral
status: validated
risk_level: medium
milestone: v1
revision: 2
charter-revision: 2
created: 2026-06-03
updated: 2026-06-03
source-manifest:
  sha: "07514c6"
  files:
    - extensions/data-migration/engine/backends/__init__.py
    - extensions/data-migration/engine/backends/conformance.py
    - extensions/data-migration/engine/backends/errors.py
    - extensions/data-migration/engine/backends/factory.py
    - extensions/data-migration/engine/backends/fake.py
    - extensions/data-migration/engine/backends/roles.py
    - extensions/data-migration/engine/backends/tests/__init__.py
    - extensions/data-migration/engine/backends/tests/test_conformance_fake.py
    - extensions/data-migration/engine/backends/tests/test_factory.py
    - extensions/data-migration/engine/backends/tests/test_fake.py
    - extensions/data-migration/engine/backends/tests/test_types.py
    - extensions/data-migration/engine/backends/types.py
  computed-at: "2026-06-03T19:52:15.790Z"
drift_detected: true
---

## Behavioral Contract

This spec defines the **backend abstraction's contract surface**: the three role interfaces
(`EntitySource`, `StatusSink`, `EntityRegistrar`), the cross-adapter data shapes (`EntityRecord`,
`DependencyEdge`), the `resolve_backend(config)` factory, the **in-memory fake adapter** (the
reference implementation + the test double the migration-engine specs inject), and the
**adapter-conformance suite** every adapter must pass. The engine and skills depend only on these
roles; concrete adapters (adev-native, beads) implement them.

### Role interfaces (normative)

```
EntitySource:
  list_entities() -> [EntityRecord]                       # {id, entity_type, upstreams[]}
StatusSink:
  upsert_status(entity_id, phase, state)                  # state ∈ {done, blocked, in-progress}
  set_blocked_reason(entity_id, reason)                   # reason = enumerated phase_blocked code
  sync_edges(edges)                                       # converges: add missing, remove stale
EntityRegistrar:
  register_entities(entities) -> RegisterResult           # idempotent; dedupe by id
  create_edges(edges) -> EdgeResult                       # idempotent; dedupe by {from,to}
```

`EntityRecord = {id: "<entity_type>:<slug>", entity_type, upstreams: ["<id>"], phase_status?, state?, blocked_reason?}`.
`DependencyEdge = {from: <downstream_id>, to: <upstream_id>}`. The `<entity_type>:<slug>` id is the
cross-adapter key, matching the engine's entity-id format.

## System Constitution Reference

- **Principle:** "Backend- and tooling-agnostic by contract." — Consumers see only these roles; no concrete backend leaks through.
- **Principle:** "Disk + backend are the only truth … single writer per derived state." — Adapters persist/serve; they never invent phase state.
- **Principle:** "Fail visibly, never silently." — Every operation follows the engine-wide exit-code convention (0/1/2/3); failures are named.
- **Principle:** "Credentials by name only." — Adapters needing auth reference env-var names.

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| Role + data-shape definitions | `EntitySource`/`StatusSink`/`EntityRegistrar` + `EntityRecord`/`DependencyEdge` | small |
| `resolve_backend(config)` | Factory: `BackendConfig` → adapter; `UNKNOWN_BACKEND` on bad name | small |
| Fake adapter | In-memory impl of all three roles + a recorded call log | medium |
| Idempotency + convergence | Dedupe entities/edges; `sync_edges` add-missing/remove-stale | small |
| Adapter-conformance suite | Parametrized suite asserting the role contracts for any adapter | medium |
| Tests | Conformance run against the fake; **fixture-target** | medium |

## Visual Expectations

Not applicable — library capability, no UI.

## Acceptance Criteria

- [ ] The three role interfaces and the `EntityRecord`/`DependencyEdge` shapes are defined with the signatures above.
- [ ] `resolve_backend(config)` returns the adapter for `backend ∈ {fake, adev-native, beads}`; an unknown backend → `UNKNOWN_BACKEND` (exit 2).
- [ ] The fake adapter implements all three roles in-memory and records a call log (for engine tests).
- [ ] `register_entities`/`create_edges` are idempotent (re-registering an entity / re-adding an edge is a no-op; dedupe by `id` / `{from,to}`).
- [ ] `sync_edges` converges the edge set (adds missing, removes stale) — not additive-only.
- [ ] An entity id not matching `<entity_type>:<slug>` (parts `^[a-z][a-z0-9_]*$` : `^[a-z0-9_\-]+$`) → `INVALID_ENTITY_ID` (exit 2).
- [ ] The **adapter-conformance suite** asserts the role contracts (idempotency, convergence, round-trip, id format) and is reusable against any adapter.
- [ ] **Fixture-target (charter contract):** the fake adapter round-trips the `adev-migrations-eval` entity set (`stg_customers/orders/products`, `order_summary`) and the `stg_* → order_summary` `depends_on` edges through register → list → sync_edges → list.
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- A `BackendConfig` (at least `backend`) is supplied to `resolve_backend`.
- The fake adapter holds all state in memory (no filesystem/network); it is the test substrate.

## Behaviors

- **When** `resolve_backend({backend: "fake"|"adev-native"|"beads", ...})` is called, **then** it returns an adapter implementing all three roles; an unknown `backend` → `UNKNOWN_BACKEND:<name>` exit 2.
- **When** `register_entities(es)` is called on the fake, **then** each entity is stored keyed by `id`; re-registering an existing `id` updates in place (no duplicate) and reports it in `RegisterResult.unchanged`.
- **When** `create_edges(edges)` is called, **then** each `{from,to}` is stored once; a duplicate edge is a no-op.
- **When** `list_entities()` is called, **then** it returns every registered `EntityRecord` with its `upstreams[]`.
- **When** `upsert_status(id, phase, state)` is called, **then** the entity's `phase_status`/`state` is set; re-calling with the same values is a no-op (idempotent).
- **When** `set_blocked_reason(id, reason)` is called with `reason` in the enumerated `phase_blocked` set (`{upstream-not-ready, dangling-upstream, no-driver}` — the codes the engine emits), **then** the reason is recorded; clearing (re-`upsert_status` to non-blocked) removes it. A non-enumerated reason → `INVALID_STATE` exit 2 (no separate `INVALID_REASON` code).
- **When** `sync_edges(edges)` is called, **then** the stored edge set is made to equal `edges` (missing added, stale removed).
- **When** any role method receives an `entity_id` failing the id format, **then** it fails with `INVALID_ENTITY_ID:<id>` (bounded to 128 chars) exit 2.

## Postconditions

- After `register_entities` + `create_edges`, `list_entities()` reflects exactly the registered entities, and the edge set equals the created/synced edges.
- The fake's call log records every mutating call (for engine-test assertions).
- On any failure, exactly one named error code is emitted; no partial mutation persists.
- **`list_entities()` is unbounded in v1** (no pagination) — by design; entity counts are assumed bounded by project scale (hundreds, not millions). Pagination is a v2 concern if adapter perf warrants.

## Error Cases

| Condition | Expected Behavior | Error Code |
|-----------|-------------------|------------|
| Unknown backend in config | Fail fast | `UNKNOWN_BACKEND` (exit 2) |
| Entity id not `<entity_type>:<slug>` | Fail fast (bounded echo) | `INVALID_ENTITY_ID` (exit 2) |
| `upsert_status` state not in `{done,blocked,in-progress}` | Fail fast | `INVALID_STATE` (exit 2) |
| Edge endpoint id malformed | Fail fast | `INVALID_ENTITY_ID` (exit 2) |
