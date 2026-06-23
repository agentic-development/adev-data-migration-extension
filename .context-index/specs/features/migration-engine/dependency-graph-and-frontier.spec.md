# Live Spec: Dependency Graph and Frontier — edges, readiness gate, phase_ready / phase_blocked / phase_backlog

<!-- Live Spec within the migration-engine charter.
     Parent Charter: .context-index/specs/features/migration-engine/charter.md -->

---
charter: migration-engine
kind: behavioral
status: validated
risk_level: medium
milestone: v1
revision: 3
charter-revision: 4
created: 2026-06-03
updated: 2026-06-03
source-manifest:
  sha: "b007e6a"
  files:
    - extensions/data-migration/engine/backends/errors.py
    - extensions/data-migration/engine/dependency_graph.py
    - extensions/data-migration/engine/lifecycle_errors.py
    - extensions/data-migration/engine/phase_backlog.py
    - extensions/data-migration/engine/phase_blocked.py
    - extensions/data-migration/engine/phase_ready.py
    - extensions/data-migration/engine/tests/test_dependency_graph.py
    - extensions/data-migration/engine/tests/test_frontier_fixture_target.py
    - extensions/data-migration/engine/tests/test_phase_backlog.py
    - extensions/data-migration/engine/tests/test_phase_blocked.py
    - extensions/data-migration/engine/tests/test_phase_ready.py
  computed-at: "2026-06-03T22:19:45.889Z"
drift_detected: true
---

## Behavioral Contract

This spec defines the **cross-entity** layer: derive the `depends_on` dependency graph from each
entity's declared upstreams, and compute the three cross-entity views the orchestrator dispatches
from — **`phase_ready`** (the dispatchable frontier), **`phase_blocked`** (the not-ready set with a
classified reason), and **`phase_backlog`** (an entity's remaining phase chain, for `--optimize`
critical-path ordering). All three are **read-only** and recompute from disk every call. An entity's
current/next phase + driver come from `next_action` (its tagged-union result); the entity set and
its upstream edges come from the **task-backends interface** (the EntitySource role). The readiness
gate holds a downstream entity until each upstream has reached the contract's
`dependencies.default_required_upstream_phase`.

### Consumed contract — EntitySource (provided by task-backends)

```
list_entities() -> [{id: "<entity_type>:<slug>", entity_type, upstreams: ["<id>", ...]}]
```

`upstreams` is a flat list of entity ids. The engine treats this as an input; it never reaches into
a concrete backend. **Edges are materialized as `{from: <downstream_id>, to: <upstream_id>}`**
(downstream depends_on upstream) — the same `{from, to}` shape `backend-status-projection`'s
`sync_edges` consumes and the charter's DependencyEdge defines.

### Readiness gate (v1 — global required phase)

The required upstream phase is the contract's single `dependencies.default_required_upstream_phase`
applied to **every** edge. **There is no per-edge override in v1** (neither the `migration-phases@1`
contract nor the EntitySource `upstreams` shape can carry one); a per-edge override is deferred.

## System Constitution Reference

- **Principle:** "Disk + backend are the only truth." — The frontier is recomputed each call from the entity registry + lifecycle logs; no persisted frontier state.
- **Principle:** "Fail visibly, never silently … missing upstreams … recorded, never silently truncated." — A downstream whose upstream has no registry entry is reported as `dangling-upstream`, never dropped.
- **Principle:** "Backend- and tooling-agnostic by contract." — Entities/edges are read through the EntitySource interface, never a concrete backend.
- **Principle:** "Delegation-only … never invents a fallback." — A per-entity `unresolved` from `next_action` is captured as `no-driver` (not silently dropped, not fabricated).

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| Edge derivation | Build `{from, to}` `depends_on` edges from each entity's `upstreams`; attach the global required phase | medium |
| Readiness gate | next phase ready iff predecessor reached AND every upstream ≥ required phase | medium |
| `phase_ready` | Emit the dispatchable `(entity, next_phase)` frontier as JSON | small |
| `phase_blocked` | Emit not-ready entities + classified reason (with precedence) | medium |
| `phase_backlog` | Emit remaining phase chain per entity (critical-path length) | small |
| Cycle detection + bounds | Detect cycles; enforce entity-count guard; bound output id lists | small |
| Tests | ready/blocked/backlog/dangling/cycle/bounds; **fixture-target** (stg_* → order_summary) | medium |

## Visual Expectations

Not applicable — CLI/library capability, no UI.

## Acceptance Criteria

- [ ] `depends_on` edges are derived from each entity's `upstreams`, materialized as `{from: downstream, to: upstream}`, each gated on the global `dependencies.default_required_upstream_phase` (no per-edge override in v1).
- [ ] `phase_ready` returns exactly the `(entity, next_phase)` tuples whose `next_action.status == "ready"`, predecessor reached, AND every upstream has reached the required phase.
- [ ] `phase_blocked` returns each not-ready entity with a reason in `{upstream-not-ready, dangling-upstream, no-driver}` (terminal is NOT a blocked reason — see below) and the implicated upstream(s); when multiple apply, precedence is `dangling-upstream > no-driver > upstream-not-ready`.
- [ ] Terminal entities (`next_action.status == "terminal"`) are EXCLUDED from both the frontier and the blocked set (a separate partition class), not reported as blocked.
- [ ] A per-entity `next_action.status == "unresolved"` (exit 3) is **caught** and reported in `phase_blocked` as `no-driver`; it does NOT set the frontier process's exit code.
- [ ] A declared upstream with no registry entry yields a `dangling-upstream` entry (id validated + bounded to 128 chars in output) — never a silent drop, never a whole-frontier abort.
- [ ] `phase_backlog` returns an entity's ordered remaining phases (current→terminal) and the chain length.
- [ ] A dependency cycle is detected and reported as `DEPENDENCY_CYCLE:<entities>` (exit 2), the member list bounded to ≤10 ids with a `+N more` suffix — not an infinite loop.
- [ ] If `EntitySource.list_entities()` returns more than the configured cap (default 10,000), fail with `ENTITY_SET_TOO_LARGE` (exit 2) before graph construction.
- [ ] All three CLIs are read-only and recompute from disk each call (idempotent reads).
- [ ] **Fixture-target (charter contract):** over the `adev-migrations-eval` entity set (staging `stg_customers/orders/products` as upstreams of `order_summary`), with staging not yet at the required phase, `phase_ready` excludes `order_summary`'s gated phase and `phase_blocked` reports it `upstream-not-ready`; once staging reaches the required phase, `order_summary` enters the frontier.
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- The phase contract loads cleanly; `get_phase`/`next_action` are available.
- The EntitySource interface is available (task-backends), or an injected registry for tests.
- All three operations perform no writes.

## Behaviors

- **When** `phase_ready` runs, **then** for each entity it reads `next_action`; it includes `(entity, next_phase)` iff `status == "ready"`, the predecessor phase is reached, AND every `depends_on` upstream has reached the required phase.
- **When** an entity's `next_action.status == "terminal"`, **then** it is excluded from both frontier and blocked set (nothing to dispatch; not a blocker).
- **When** an entity's `next_action.status == "unresolved"`, **then** it is excluded from `phase_ready` and reported in `phase_blocked` with reason `no-driver`; the exit-3 is caught per-entity and does not propagate to the frontier's process exit code.
- **When** a downstream's upstream has NOT reached the required phase, **then** `phase_blocked` lists it with reason `upstream-not-ready` and names the blocking upstream(s).
- **When** a declared upstream id has no registry entry (or fails the entity-id charset), **then** `phase_blocked` lists the downstream with reason `dangling-upstream` and the missing id (sanitized to printable, ≤128 chars); the rest of the frontier is unaffected.
- **When** more than one reason applies to an entity, **then** the reported reason follows precedence `dangling-upstream > no-driver > upstream-not-ready`.
- **When** the dependency graph contains a cycle, **then** the CLIs fail with `DEPENDENCY_CYCLE:<≤10 ids +N more>` and exit 2, emitting no partial frontier.
- **When** the entity set exceeds the configured cap, **then** they fail with `ENTITY_SET_TOO_LARGE:<count>` and exit 2 before graph construction.
- **When** `phase_backlog` is given an entity, **then** it returns the ordered phases from the current phase (exclusive) to the terminal phase (inclusive) and the count.
- **When** any of the three is called twice with no intervening `stamp`, **then** results are byte-identical (idempotent read).

## Postconditions

- The filesystem is unchanged (read-only).
- `phase_ready` ∪ `phase_blocked`(next-phase entities) ∪ terminal(excluded) partitions the entity set disjointly — no entity is silently absent, and `terminal` is a distinct class from `phase_blocked`.
- Per the charter "tolerated faults are counted and surfaced" invariant, `phase_blocked` output is **grouped by reason as counted, listed sets** (`dangling_upstreams[]`, `no_driver[]`, `upstream_not_ready[]`); the CLI exits 0 (the query succeeded) while the counts make every tolerated fault visible. Hard faults (cycle, oversize, `*_UNAVAILABLE`, path-escape) follow the engine-wide exit-2 fail-fast convention.
- On a cycle or oversize set, no partial frontier is emitted.

## Error Cases

| Condition | Expected Behavior | Error Code |
|-----------|-------------------|------------|
| Dependency cycle | Fail fast, no partial frontier | `DEPENDENCY_CYCLE` (exit 2) |
| Entity set over cap | Fail before graph construction | `ENTITY_SET_TOO_LARGE` (exit 2) |
| Dangling upstream (no registry entry / bad id) | Report in `phase_blocked` (bounded id), continue | (reason `dangling-upstream`, exit 0) |
| Per-entity `next_action` unresolved | Catch; report in `phase_blocked` | (reason `no-driver`, exit 0) |
| EntitySource unavailable | Fail fast | `ENTITY_SOURCE_UNAVAILABLE` (exit 2) |
| Contract / log path escape | Reject before read | `PATH_ESCAPE` (exit 2) |
