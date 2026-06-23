---
status: approved
kind: feature
domain: software
revision: 2
updated: 2026-06-23
---

# Feature Charter: migration-inventory

## Business Intent

The migration-inventory module is the **central, typed, queryable graph layer** over a
migration's entities, and the **single system of record for dependency topology and entity
metadata**. Where `migration-engine` owns the phase state machine and lifecycle log, and the
task backend owns work-tracking, migration-inventory owns *what the entities are, what they
depend on, and what is known about them*. It persists that truth as a git-tracked text store
(merge-friendly), serves it through a fast derived index, exposes a multi-verb read CLI plus a
controlled driver-facing write surface, and builds an `InventoryGraph` whose closed node
taxonomy is enforced by construction. Every driver and engine read/write of dependencies or
metadata flows through this one module — never out-of-band — so the migration always has a
single, authoritative, conflict-resolvable picture of its own shape.

## Scope and Boundaries

### In Scope

- **Inventory store (text-as-truth + derived index).** A git-tracked `inventory.jsonl`
  (canonical, one entity per line, sorted by id, sorted keys) as the **source of truth**, plus a
  **gitignored** derived **SQLite** index (`inventory.db`) for fast indexed reads. `metadata` is
  a JSON column; topology is an indexed `edges` table; schema is versioned via
  `PRAGMA user_version`. `sqlite3` is stdlib — no dependency approval needed.
- **Sync mechanics (beads-style).** `import` (JSONL → DB, triggered on content-hash/mtime change,
  making `git pull`/merge transparent) and `flush` (DB → JSONL after writes, keeping the text
  truth current). Single-writer, atomic temp-write + rename.
- **`InventoryGraph` object** with a single **`_add_typed_node` chokepoint** enforcing a closed
  `NODE_TYPES` enum (`entity`, `phase_event`), guarded by a build-failing grep test forbidding
  direct backend `add_node` calls.
- **Pluggable graph backend.** A thin internal interface with two implementations — a
  **rustworkx** backend (graph-native algorithms) and a **stdlib** backend (reusing
  `engine/dependency_graph.py`) — selected by availability and **kept at parity by one shared
  test suite** run against both.
- **One open `metadata: dict` field on `EntityRecord`** — opaque to the engine, carried onto
  graph nodes as attributes; the home for all project-specific, per-type data. *(Backend-record
  change — prerequisite approval gate; see Dependencies.)*
- **Multi-verb read CLI** (`engine/bin/inventory_query.py`): `ready`, `deps`, `upstream`,
  `downstream`, `blockers`, `requires`, `show`, `metrics`, `lineage`; `--dry-run`, structured
  JSON on stdout, named error codes, the engine's uniform exit-code space, and a generic
  `--attr key=value` filter over `metadata`.
- **Controlled driver-facing write surface** (single-writer CLI): `set-metadata <id> key=value`,
  `add-dep <from> <to>`, `remove-dep <from> <to>` — the *only* sanctioned path for a driver to
  persist metadata or dependencies during orchestration.
- **Access-surface guard test.** A grep/lint check that fails the build if any driver/engine code
  reads `inventory.db` or raw `inventory.jsonl` directly outside the inventory module.

### Out of Scope

- **Source enumeration / deployment probes** — consumer-supplied drivers (the existing bootstrap
  `enumerate`/`lineage` seam); inventory consumes their output, never connects to a
  warehouse/catalog.
- **Phase / lifecycle state** — owned by `migration-engine` (lifecycle JSONL, `get_phase`,
  `stamp`); inventory never stores phase status. A driver reads `current_phase` from the engine.
- **Work-tracking (issues/epics/status)** — owned by the task backend; inventory data is
  *projected* there for visibility but never read back as truth.
- **Suitability scoring + blocker-root-cause chains** — deferred.
- **Graph renderers** (`to_mermaid`/`to_dot`/`to_d3_json`) — deferred.
- **Source-precedence resolution + conflict detection** — deferred; *enabled* by the metadata
  bag but not built in v1.
- **Task-tracker kinds (epic/issue) as graph nodes** — they are at most opaque entity
  attributes, never node kinds (the chokepoint guarantees this).

### Dependencies

| Dependency | Type | Description |
|-----------|------|-------------|
| migration-engine | internal module | Reuses `dependency_graph.py` (stdlib fallback backend), the phase contract, and the entity-id grammar. One-directional. |
| **migration-engine topology/frontier read realignment** | **approval gate (cross-module)** | The engine's dependency-edge derivation + frontier must source topology from the inventory store rather than the task-backend `EntitySource`. Touches `migration-engine`; coordinate before implementation. |
| **`EntityRecord.metadata` addition** | **approval gate** | Adding the open `metadata` field is a backend-record change requiring human approval. |
| rustworkx | external (optional) | Rust-backed graph algorithms; used when installed. Requires the **constitution / `pyproject.toml` / `platform-context.yaml` amendment + ADR** (approval gate) to enter the dependency-exception list. |
| task-backends | internal module | Receives projected deps/metadata for visibility (downstream sink); never a source of truth for inventory data. |
| adev-migrations-eval fixture | test fixture | Canonical entities the read CLI and write surface are exercised against. |

## Domain Model

### Entities

| Entity | Description | Key Attributes |
|--------|-------------|----------------|
| InventoryStore | Text-as-truth JSONL + derived SQLite index | `jsonl_path`, `db_path`, `schema_version`, sync state |
| EntityRecord (extended) | Canonical entity record + open bag | existing fields + `metadata: dict` |
| InventoryGraph | Typed graph view built from the store | `backend`, nodes, edges, query/metric methods |
| GraphNode | One node in the graph | `id`, `node_type` (`entity`\|`phase_event`), attrs incl. `entity_type` + `metadata` |
| NODE_TYPES | Closed enum of allowed node kinds | `{entity, phase_event}` |
| GraphBackend | Pluggable algorithm provider | `kind` (`rustworkx`\|`stdlib`); identical method surface |

### Relationships

- The **InventoryStore** holds entities + topology + metadata; `inventory.jsonl` is truth,
  `inventory.db` is a derived index rebuilt from it on change.
- An **InventoryGraph** is built from the store: each entity record → one `entity` **GraphNode**;
  each dependency → one directed edge. A **GraphBackend** supplies the algorithms.
- A node's `entity_type` (table/pipeline/…) is an **attribute**, not a node kind; the closed
  `NODE_TYPES` is inventory-owned (engine-respected), `entity_type` is project-owned.
- The task backend is **downstream** of the store: inventory data flows *to* it, never *from* it.

### Invariants

- **Single source of truth.** Dependency topology and entity metadata live only in the inventory
  store; no second authoritative copy exists. (Single-writer rule.)
- **Single access surface.** All driver/engine access to deps + metadata goes through the
  inventory CLI/API; direct reads of `inventory.db` or raw `inventory.jsonl` outside the module
  are forbidden and build-enforced by a guard test.
- **Derived index is never truth.** `inventory.db` is gitignored and regenerable; deleting it
  loses nothing. Merges happen on the JSONL; the DB auto-rebuilds on the next read.
- **Typed-node chokepoint.** All node insertion flows through `_add_typed_node`; `node_type` must
  be in the closed `NODE_TYPES`. (Principle 3)
- **Backend parity.** rustworkx and stdlib backends return identical results; verified by one
  shared suite over both.
- **Disk is the only truth (idempotency).** The graph is rebuilt from the store each invocation;
  no private state. Re-reading the DB is O(1) open + indexed query, not a full text parse.
  (Principle 2)
- **Metadata is opaque.** The engine never branches on `metadata` keys; only consumers / inventory
  config interpret them.
- **Fail visibly.** Dangling upstreams, dropped nodes, oversize graphs, and post-merge JSONL
  breakage are counted + listed in output, never silently dropped. (Principle 6)
- **Downstream-only backend.** Deps/metadata projected to the task backend are never read back as
  truth.

## Capability Map

| Capability | Description | Priority | Milestone | Status |
|-----------|-------------|----------|-----------|--------|
| Inventory store (JSONL truth + SQLite index + sync) | Canonical git-tracked JSONL + gitignored derived SQLite index; `import`/`flush` sync; atomic single-writer | must-have | v1 | review-passed |
| `EntityRecord.metadata` bag | Add one open opaque dict to the canonical record *(approval gate)* | must-have | v1 | review-passed |
| Typed-node graph core + chokepoint | `InventoryGraph` + `_add_typed_node` + closed `NODE_TYPES` + grep guard test | must-have | v1 | review-passed |
| Pluggable graph backend (rustworkx + stdlib) | Two backends behind one interface, selected by availability | must-have | v1 | review-passed |
| Backend parity test suite | One suite asserting identical results across both backends | must-have | v1 | review-passed |
| Multi-verb read CLI | `ready`/`deps`/`upstream`/`downstream`/`blockers`/`requires`/`show`/`metrics`/`lineage`; `--dry-run`; JSON; `--attr` filter | must-have | v1 | review-passed |
| Controlled driver write surface | `set-metadata`/`add-dep`/`remove-dep` single-writer verbs | must-have | v1 | review-passed |
| Access-surface guard test | Build-failing check forbidding direct DB/JSONL reads outside the module | must-have | v1 | review-passed |

## Deferred Capabilities

| Capability | Reason | Target | Depends On |
|-----------|--------|--------|-----------|
| Suitability scoring + blocker-root-cause chains | Ranking is a refinement over a correct frontier | v2 | graph core |
| Graph renderers (mermaid/dot/d3 + budget guard) | Visualization, not analysis core | v2 | graph core |
| Source-precedence resolution + conflict detection | Reconciling disagreeing data sources; needs multi-source metadata conventions | v2 | metadata bag |
| Per-entity-type metadata schema validation | Optional type-safety on the open bag (fail-visibly) | v2 | metadata bag |
| Recursive-CTE query pushdown | Push transitive traversals into SQL for very large graphs | v2 | inventory store |

## Interface Contracts

### Exposed APIs

| Interface | Type | Description |
|-----------|------|-------------|
| `inventory.jsonl` | file format | Canonical git-tracked source of truth (one entity per line) |
| `inventory_query` | CLI | Multi-verb read CLI + controlled write verbs; JSON stdout; uniform exit codes |
| `InventoryGraph` | Python API | Typed graph + query/metric surface over entities |
| `EntityRecord.metadata` | record field | Open, opaque, consumer-defined attribute bag |

### Consumed APIs

| Interface | Source Module | Description |
|-----------|---------------|-------------|
| `dependency_graph` functions | migration-engine | Stdlib fallback backend (edges/cycle/ready/blocked) |
| `migration-phases.yaml` | migration-engine | Phase/ordering context for graph queries |
| rustworkx API | external (optional) | Graph-native algorithms when installed |
| task-backend projection | task-backends | Sink for projected deps/metadata (downstream only) |
| `sqlite3` | Python stdlib | Derived index storage engine |

## Quality Attributes

| Attribute | Requirement |
|-----------|-------------|
| Portability | Pure-Python stdlib path (`sqlite3` + stdlib graph) keeps the extension installable with **zero compiled deps**; rustworkx is optional acceleration, never required. |
| Performance | DB reads are O(1) open + indexed query (no full text parse); JSONL parsed only when changed; rustworkx provides graph-native algorithms at scale; sub-second queries over thousands of entities. |
| Conflict resolution | Source-of-truth JSONL is canonical + line-oriented → git merges cleanly; only same-entity edits conflict; the derived DB auto-rebuilds post-merge. |
| Backend parity | rustworkx and stdlib backends produce identical results; enforced by a shared test suite. |
| Idempotency | Graph rebuilt from the store each invocation; `import`/`flush` are no-ops when nothing changed; no private state. |
| Centralization | All driver/engine deps + metadata access flows through the inventory module; build-enforced by the access-surface guard test. |
| Observability | Every CLI emits structured JSON; tolerated faults counted + listed. |
| Security | Path containment on all store paths (repo-root descendant); credentials by env-var name only; no secrets in output; the derived index is never unpickled (JSON/SQL only). |
| Testability / fixture-target | At least one acceptance check per spec runs the read CLI and write surface against the `adev-migrations-eval` fixture, in addition to synthetic unit tests. |
