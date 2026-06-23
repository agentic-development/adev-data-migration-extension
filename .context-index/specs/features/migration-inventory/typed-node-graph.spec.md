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
  sha: "982c1c5"
  files:
    - extensions/data-migration/engine/inventory/__init__.py
    - extensions/data-migration/engine/inventory/errors.py
    - extensions/data-migration/engine/inventory/graph.py
    - extensions/data-migration/engine/tests/test_inventory_graph.py
    - extensions/data-migration/engine/tests/test_inventory_graph_fixture_target.py
    - extensions/data-migration/engine/tests/test_inventory_graph_guard.py
  computed-at: "2026-06-23T14:57:35.125Z"
drift_detected: true
---

# Live Spec: Typed-node InventoryGraph + chokepoint

Builds the `InventoryGraph` from the inventory store: entities become typed nodes, declared
upstreams become directed edges. All node insertion flows through a single `_add_typed_node`
chokepoint enforcing a closed `NODE_TYPES` enum, so the graph provably contains only allowed
node kinds (no vendor/task-tracker leakage). This is the structural core every query, backend,
and CLI sits on. Graph algorithms themselves are provided by the pluggable backend (separate
spec); this spec owns construction, the chokepoint, the taxonomy, and dangling/placeholder
handling.

## Behavioral Contract

`InventoryGraph` is a pure function of the store: rebuilt each invocation, no private state.
Each entity record → exactly one node of `node_type="entity"` carrying `id`, `entity_type`, and
`metadata` as attributes. Each `upstreams` entry → one directed edge `downstream → upstream`.
The only path that adds a node is `_add_typed_node`, which rejects any `node_type` outside the
closed `NODE_TYPES = {entity, phase_event}`. A build-time guard test forbids any other
node-insertion path. `entity_type` (table/pipeline/…) is a node *attribute*, never a node kind.

**`phase_event` is reserved, not populated in v1.** The enum includes `phase_event` to reserve
taxonomy space for a future engine-overlay; **no v1 behavior constructs a `phase_event` node**
and this spec defines no producer for it. v1 construction yields only `entity` (and
placeholder-`entity`) nodes.

**Id validation is delegated to the store.** The graph does not re-validate the
`<entity_type>:<slug>` grammar — `inventory-store` is the sole id-grammar validator
(`INVALID_ENTITY_ID`); the graph consumes already-validated records. Construction uses
**iterative** (non-recursive) traversal so a deep/wide adversarial graph cannot exhaust the
Python stack. Dangling upstreams are already counted by the store; the graph additionally
materializes each as a `placeholder=True` node (the two layers do not double-count).

## System Constitution Reference

- **Principle 3 — Closed taxonomy, no vendor leakage.** The chokepoint + closed `NODE_TYPES`
  structurally prevent task-tracker (epic/issue) or vendor kinds from becoming nodes.
- **Principle 2 — Disk is truth (idempotency).** The graph is rebuilt from the store every call.
- **Principle 6 — Fail visibly.** Dangling upstreams become surfaced placeholder nodes + counts,
  never silently dropped or silently auto-vivified.

## Actionable Task Map

| Task | Description | Complexity |
|------|-------------|------------|
| `NODE_TYPES` enum | Closed set `{entity, phase_event}` | S |
| `_add_typed_node` chokepoint | The sole node-insertion method; validates `node_type` | S |
| Graph construction | Store records → nodes; upstreams → edges | M |
| Placeholder handling | Dangling upstream → placeholder node via chokepoint before edge | M |
| Grep guard test | Build fails if any code adds nodes outside the chokepoint | S |
| Self-edge / spurious defenses | Drop self-references at edge-emit | S |
| Unit + fixture-target tests | Construction parity over `adev-migrations-eval` entities | M |

## Visual Expectations

None — in-memory graph object; visualization is a deferred (renderers) capability.

## Acceptance Criteria

- [ ] Every entity record yields exactly one `entity` node with `id`/`entity_type`/`metadata` attrs.
- [ ] Every upstream yields one directed `downstream → upstream` edge; self-edges are dropped.
- [ ] `_add_typed_node` rejects a `node_type` outside `NODE_TYPES` with `INVALID_NODE_TYPE`.
- [ ] The grep guard test fails the build on any direct node-add bypassing the chokepoint.
- [ ] A dangling upstream produces a `placeholder=True` node (added via the chokepoint) and is
      counted in the build summary.
- [ ] Tables and pipelines are both `node_type="entity"`, distinguished by `entity_type` attr.
- [ ] At least one acceptance check builds the graph from the `adev-migrations-eval` fixture.
- [ ] Quality gates pass; no constitutional violations.

## Preconditions

- The inventory store (entities + upstreams + metadata) is readable.
- The store record shape exposes `metadata` (or the store-local equivalent until the gate lands).

## Behaviors

- **When** the graph is built from the store, **then** each entity record becomes one
  `node_type="entity"` node carrying `id`, `entity_type`, and `metadata` attributes.
- **When** an entity declares an upstream present in the store, **then** a directed edge
  `downstream → upstream` is added.
- **When** a node is added with a `node_type` not in `NODE_TYPES`, **then** `_add_typed_node`
  raises `INVALID_NODE_TYPE`.
- **When** code attempts to add a node by any path other than `_add_typed_node`, **then** the
  grep guard test fails the build, naming the offending location.
- **When** a declared upstream has no entity record, **then** a `placeholder=True` node is added
  through the chokepoint before the edge, and the dangling upstream is counted in the summary.
- **When** an entity declares itself as an upstream, **then** the self-edge is dropped.
- **When** the graph is rebuilt from unchanged store data, **then** the result is identical
  (pure function; no private state).

## Postconditions

- The graph contains only nodes whose `node_type ∈ NODE_TYPES`.
- Node/edge sets are a deterministic function of the store contents.
- Dangling upstreams are represented as placeholder nodes and surfaced in counts.

## Error Cases

| Condition | Expected behavior | Exit code |
|-----------|-------------------|-----------|
| `node_type` outside `NODE_TYPES` | `INVALID_NODE_TYPE` naming the value | 2 |
| Node added outside the chokepoint | grep guard build/test failure naming the location | 2 |
| Entity id violates `<entity_type>:<slug>` grammar | `INVALID_ENTITY_ID` naming the id | 2 |
| Dangling upstream | placeholder node + counted in summary; build continues | 0 |
