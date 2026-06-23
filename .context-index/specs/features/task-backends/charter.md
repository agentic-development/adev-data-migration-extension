---
status: approved
kind: feature
domain: software
revision: 2
updated: 2026-06-03
---

# Feature Charter: task-backends

## Business Intent

task-backends is the **pluggable backend abstraction** that lets the migration engine and skills read
the entity registry, project phase status, and manage cross-entity dependency edges against *any*
issue/task backend without coupling to a vendor. It is the seam between "what the engine knows"
(lifecycle-log truth + migration topology) and a concrete tracker. It exists so a consuming project
can pick its backend (beads, or adev's native task board) and the engine code never changes — the
engine sees only role interfaces, adapters do the vendor-specific work.

## Scope and Boundaries

### In Scope

- **Three role interfaces** the engine + skills consume:
  - `EntitySource` — read the entity registry: `list_entities() → [{id, entity_type, upstreams[]}]`.
  - `StatusSink` — project state: `upsert_status(id, phase, state)`, `set_blocked_reason(id, reason)`,
    `sync_edges(edges)`.
  - `EntityRegistrar` — the scaffolding write side (used later by `migrate-bootstrap`):
    `register_entities(entities)`, `create_edges(edges)` — idempotent.
- An **adev-native adapter** implementing the three roles over adev's task board
  (`tasks.json` / `getIssueManager`): entities as epics/issues, fields/labels for phase-status, issue
  links for `depends_on`.
- A **beads adapter** implementing the three roles over the `br` CLI: epics-as-entities, labels for
  phase-status, `br dep` for edges.
- A **fake (in-memory) adapter** — the test double the migration-engine specs inject for their tests.
- **Adapter resolution** from config (which backend + connection settings).
- **Idempotent writes** (dedupe entities by id, no duplicate edges, no churn on unchanged state).

### Out of Scope

- The engine logic (`migration-engine` owns `next_action`/frontier/projection); this module only
  stores/serves what the engine computes.
- The skills (`migrate-bootstrap`/`migrate-orchestrate`).
- The phase contract (`phase-contract-core`).
- Deriving migration topology / lineage (project-supplied; this module only persists the result).

### Dependencies

| Dependency | Type | Description |
|-----------|------|-------------|
| adev issue board | shared library | `getIssueManager(manifest)` / `tasks.json` — backs the adev-native adapter. |
| beads (`br`) | external CLI (optional) | Backs the beads adapter; required only when that adapter is selected. |
| (reverse) migration-engine | internal module | Consumes this module's role interfaces; this module must satisfy the shapes its specs pinned (`EntitySource`/`StatusSink`). |

## Domain Model

### Entities

| Entity | Description | Key Attributes |
|--------|-------------|----------------|
| BackendAdapter | One backend's implementation of the three roles | `name`, `capabilities`, role methods |
| EntityRecord | A migration entity as the backend stores it | `id` (`<entity_type>:<slug>`), `entity_type`, `upstreams[]`, `phase_status?`, `state?`, `blocked_reason?`, `metadata{}` (opaque consumer bag, default `{}`; the engine never reads its keys; per Principle 4 it holds credential **names**, never literal secrets) |
| DependencyEdge | A `depends_on` relation | `from` (downstream), `to` (upstream) |
| BackendConfig | Which adapter + its settings | `backend` (`adev-native`\|`beads`\|`fake`), connection/config fields |

### Relationships

- A **BackendConfig** resolves to exactly one **BackendAdapter** that implements `EntitySource` +
  `StatusSink` + `EntityRegistrar`.
- **EntityRecord** and **DependencyEdge** are the cross-adapter data shapes; every adapter maps them
  to/from its vendor representation.

### Invariants

- **Adapters are interchangeable.** Consumers depend only on the role interfaces; no engine/skill code
  references a concrete backend. (Constitution Principle 3.)
- **Idempotent writes.** Re-registering an entity, re-setting a status, or re-syncing edges produces
  no duplicates and no churn on unchanged state.
- **The backend is a projection, never a source of truth.** Adapters persist/serve what the engine +
  inventory computed; an adapter never invents phase state. (Principle 2.)
- **`<entity_type>:<slug>` is the cross-adapter key**, matching the engine's entity-id format.
- **Credentials by name only** for any backend needing auth (beads remote, future adapters).

## Capability Map

| Capability | Description | Priority | Milestone | Status |
|-----------|-------------|----------|-----------|--------|
| Role interfaces | Define `EntitySource` / `StatusSink` / `EntityRegistrar` contracts + the `EntityRecord`/`DependencyEdge` shapes | must-have | v1 | validated |
| Fake adapter | In-memory adapter implementing all three roles — the engine specs' injected test double | must-have | v1 | validated |
| adev-native adapter | Implement the three roles over adev's `tasks.json` / `getIssueManager` | must-have | v1 | validated |
| beads adapter | Implement the three roles over the `br` CLI (`br dep` for edges) | must-have | v1 | validated |
| Adapter resolution | Resolve `BackendConfig` → adapter (from manifest / migration config) | must-have | v1 | validated |
| Idempotent writes | Dedupe entities + edges; no churn on unchanged state, across all adapters | must-have | v1 | validated |
| Adapter-conformance suite | One shared test suite every adapter must pass (incl. the fake) | should-have | v1 | validated |

## Deferred Capabilities

| Capability | Reason | Target Milestone | Depends On |
|-----------|--------|------------------|------------|
| Additional adapters (GitHub Issues, Jira) | Prove the interface with two adapters first | v2 | Role interfaces |
| Bidirectional sync (pull external board edits back) | One-way projection is sufficient for v1 | v2 | adev-native + beads adapters |

## Interface Contracts

### Exposed APIs

| Interface | Type | Description |
|-----------|------|-------------|
| `EntitySource` | role interface | `list_entities() → [{id, entity_type, upstreams[], metadata{}}]` (consumed by the frontier; `metadata` is the opaque consumer bag, round-tripped verbatim). |
| `StatusSink` | role interface | `upsert_status` / `set_blocked_reason` / `sync_edges` (consumed by backend-status-projection). `sync_edges` **converges** the edge set (adds missing, removes stale) — not additive-only. |
| `EntityRegistrar` | role interface | `register_entities` / `create_edges`, idempotent (consumed later by migrate-bootstrap). |
| `resolve_backend(config)` | factory | Returns the adapter for a `BackendConfig`. |
| `EntityRecord` / `DependencyEdge` | data shapes | Cross-adapter records keyed by `<entity_type>:<slug>`. `EntityRecord` carries an opaque `metadata{}` bag (default `{}`, JSON-serializable values only — a non-serializable value raises `INVALID_METADATA`) that every adapter round-trips losslessly. |

### Consumed APIs

| Interface | Source Module | Description |
|-----------|---------------|-------------|
| `getIssueManager` / `tasks.json` | adev (shared) | The adev-native adapter's storage. |
| `br` CLI | beads (external) | The beads adapter's storage. |
| engine-required interface shapes | migration-engine | The `EntitySource`/`StatusSink` shapes the engine specs pinned; this module must conform. |

## Quality Attributes

| Attribute | Requirement |
|-----------|-------------|
| Portability | Zero engine/skill coupling to any concrete backend; adapters are swappable behind the role interfaces. |
| Idempotency | Re-registering/re-projecting unchanged state is a no-op (no duplicate entities or edges). |
| Testability | A single **adapter-conformance suite** that the fake, adev-native, and beads adapters all pass; plus the fixture-target check below. |
| Security | Backend credentials referenced by env-var name only; path containment for file-based storage. |
| Observability | Adapter operations are inspectable (the fake records its call log for engine tests). |
| **Fixture-target verification (charter-level, inherited by ALL specs)** | **Every Live Spec under this charter MUST include at least one acceptance check exercised against the `adev-migrations-eval` fixture's legacy → dbt+DuckDB entity set** (`fixtures/adev-migrations-eval`) — e.g. an adapter round-trips the fixture's entities (`stg_customers/orders/products`, `order_summary`) and the `stg_* → order_summary` `depends_on` edges. Non-negotiable; `/adev:specify` and `/adev:plan` propagate it into every spec. Unit + adapter-conformance tests remain required in addition. |
