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
  sha: "d1165c0"
  files:
    - extensions/data-migration/engine/bin/inventory_query.py
    - extensions/data-migration/engine/inventory/errors.py
    - extensions/data-migration/engine/inventory/query_cli.py
    - extensions/data-migration/engine/inventory/store.py
    - extensions/data-migration/engine/tests/test_inventory_query_attr_injection.py
    - extensions/data-migration/engine/tests/test_inventory_query_cli.py
    - extensions/data-migration/engine/tests/test_inventory_query_fixture_target.py
    - extensions/data-migration/engine/tests/test_inventory_query_lineage_escaping.py
  computed-at: "2026-06-23T15:55:17.484Z"
drift_detected: true
---

# Live Spec: Inventory read CLI (multi-verb query + --attr filter)

A thin multi-verb CLI (`engine/bin/inventory_query.py`) over the `InventoryGraph`, exposing the
inventory's read surface: readiness frontier, dependency queries, blockers, entity show, metrics,
and lineage export. Every verb emits structured JSON on stdout, honors `--dry-run`, uses the
engine's uniform exit codes, and accepts a generic `--attr key=value` filter over metadata
(replacing project-specific filters). All reads flow through the inventory store + graph — never
raw files — so the CLI is a pure, idempotent view of disk truth.

## Behavioral Contract

Verbs: `ready`, `deps`, `upstream`, `downstream`, `blockers`, `requires`, `show`, `metrics`,
`lineage`. Each builds the graph from the store (through the store's auto-import freshness check)
and emits a JSON result. Verb semantics are distinct: `upstream <id>` / `downstream <id>` return
**direct** (one-hop) neighbours; `deps <id>` returns the entity's declared dependency edges;
`requires <id>` returns the **transitive upstream closure** (everything that must be migrated
before `id`); `blockers <id>` returns the subset of upstreams not yet resolved. `ready` lists
entities whose upstreams are all resolved (**topological**, not phase-gated — see
`pluggable-graph-backend`). `metrics` emits `{node_count, edge_count, ready_count,
blocked_count}`.

`--attr key=value` (repeatable, AND semantics) filters candidates by metadata equality; the
**key is validated** against `[a-zA-Z0-9_-]+` and both key and value are bound as **SQLite
parameters** (never string-concatenated into SQL or a JSON-path) so a crafted key/value cannot
inject. `show <id>` emits an entity's full record + node attributes. `lineage [--format
dot|json]` exports a backend-neutral representation with **all node ids/labels escaped** (an id
containing quotes/newlines must never break or inject into DOT/JSON). Unknown verbs/flags fail
with a usage error; queries on a missing id fail with `ENTITY_NOT_FOUND`. Inventory verbs emit
only `0` (success/no-op) or `2` (fail-fast) — the engine's `1`/`3` codes do not arise for reads.

## System Constitution Reference

- **Principle 2 — Disk is truth.** Every invocation rebuilds the graph from the store; reads are
  idempotent and stateless.
- **Principle 3 — Vendor-neutral.** The `--attr` filter is generic over metadata; no
  project-specific flags (`--country`/`--source-repo`).
- **Coding Standards — CLIs.** argv flags, `--dry-run`, structured JSON on stdout, named error
  codes, uniform exit codes, path safety.

## Actionable Task Map

| Task | Description | Complexity |
|------|-------------|------------|
| CLI scaffold | argv parsing, verb dispatch, JSON emitter, exit-code map | M |
| Read verbs | `ready`/`deps`/`upstream`/`downstream`/`blockers`/`requires`/`show`/`metrics` | M |
| `--attr` filter | Repeatable `key=value` metadata equality filter | S |
| `lineage` export | `--format dot|json` backend-neutral output | M |
| Error handling | usage / `ENTITY_NOT_FOUND` / path safety | S |
| Fixture-target tests | Run each verb against the `adev-migrations-eval` fixture | M |

## Visual Expectations

None — JSON/text on stdout. (`lineage` emits dot/json for downstream rendering, not rendered here.)

## Acceptance Criteria

- [ ] `ready` emits a JSON array of entities with all upstreams satisfied.
- [ ] `--attr key=value` filters candidates by metadata equality; repeatable for AND semantics.
- [ ] `show <id>` emits the entity record + node attributes (including `metadata`) as JSON.
- [ ] `deps`/`upstream`/`downstream`/`blockers`/`requires` return correct dependency sets.
- [ ] `metrics` emits aggregate counts (nodes, edges, ready, blocked).
- [ ] `lineage --format dot|json` emits a valid backend-neutral graph.
- [ ] Unknown verb/flag → usage error (exit 2); missing id → `ENTITY_NOT_FOUND` (exit 2).
- [ ] `--dry-run` performs no writes (reads are inherently read-only).
- [ ] Each verb has a fixture-target acceptance check; quality gates pass.

## Preconditions

- The inventory store and graph (typed-node + backend) are available.
- The store path is a repo-root descendant (path safety enforced).

## Behaviors

- **When** `ready` is invoked, **then** the CLI emits a JSON array of entities whose upstreams
  are all satisfied.
- **When** `ready` runs, **then** readiness is computed topologically (all upstreams resolved),
  never gated on phase/lifecycle state.
- **When** `--attr key=value` is supplied (one or more times), **then** candidates are filtered to
  those whose `metadata[key]` equals `value` (AND across multiple), with the key validated to
  `[a-zA-Z0-9_-]+` and key/value bound as SQLite parameters (no string concatenation).
- **When** `show <id>` is invoked for an existing entity, **then** the CLI emits its record + node
  attributes (including `metadata`) as JSON.
- **When** `upstream`/`downstream <id>` is invoked, **then** the CLI emits the **direct** (one-hop)
  neighbours; **when** `requires <id>` is invoked, **then** it emits the **transitive** upstream
  closure; **when** `deps <id>` is invoked, **then** it emits the entity's declared dependency edges.
- **When** `lineage --format dot|json` is invoked, **then** all node ids/labels are escaped so an
  id containing quotes/newlines cannot break or inject into the output.
- **When** `blockers <id>` is invoked, **then** the CLI emits the set of unsatisfied upstreams.
- **When** `metrics` is invoked, **then** the CLI emits aggregate node/edge/ready/blocked counts.
- **When** `lineage --format dot|json` is invoked, **then** the CLI emits the graph in that
  backend-neutral format.
- **When** an unknown verb or flag is supplied, **then** the CLI fails with a usage error (exit 2).
- **When** a verb targets a non-existent id, **then** the CLI fails with `ENTITY_NOT_FOUND` (exit 2).

## Postconditions

- No disk state changes (read CLI); output is a deterministic function of the store.
- Every emitted result is valid JSON on stdout with the documented schema.

## Error Cases

| Condition | Expected behavior | Exit code |
|-----------|-------------------|-----------|
| Unknown verb or flag | usage error to stderr; nothing on stdout | 2 |
| Query targets missing entity id | `ENTITY_NOT_FOUND` naming the id | 2 |
| `--attr` value malformed (no `=`) | usage error naming the bad token | 2 |
| Store path escapes repo root | `PATH_ESCAPE`; nothing emitted | 2 |
| Graph contains a cycle (for transitive verbs) | `DEPENDENCY_CYCLE` with bounded members | 2 |
| Successful query (incl. empty result) | JSON result emitted | 0 |
