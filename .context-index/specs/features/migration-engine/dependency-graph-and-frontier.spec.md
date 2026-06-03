# Live Spec: Dependency Graph and Frontier — edges, readiness gate, phase_ready / phase_blocked / phase_backlog

<!-- Live Spec within the migration-engine charter.
     Parent Charter: .context-index/specs/features/migration-engine/charter.md -->

---
charter: migration-engine
kind: behavioral
status: review-blocked
risk_level: medium
milestone: v1
revision: 1
charter-revision: 3
created: 2026-06-03
updated: 2026-06-03
---

## Behavioral Contract

This spec defines the **cross-entity** layer: derive the `depends_on` dependency graph from each
entity's declared upstreams, and compute the three cross-entity views the orchestrator dispatches
from — **`phase_ready`** (the dispatchable frontier), **`phase_blocked`** (the not-ready set with a
classified reason), and **`phase_backlog`** (an entity's remaining phase chain, for `--optimize`
critical-path ordering). All three are **read-only** and recompute from disk every call. An entity's
current phase comes from `get_phase`; its next phase + driver from `next_action`; the entity set and
its upstream edges come from the **task-backends interface** (the EntitySource role — see Consumed
contract). The readiness gate holds a downstream entity until each upstream has reached the
contract's `required_upstream_phase`.

### Consumed contract — EntitySource (provided by task-backends)

`phase_ready`/`phase_blocked` read the entity registry through a stable interface the `task-backends`
module implements:

```
list_entities()      -> [{id: "<entity_type>:<slug>", entity_type, upstreams: ["<id>", ...]}]
```

The engine treats this as an input; it never reaches into a concrete backend. This spec depends on
that interface shape; the `task-backends` charter/spec finalizes its implementation.

## System Constitution Reference

- **Principle:** "Disk + backend are the only truth." — The frontier is recomputed each call from the entity registry + lifecycle logs; no persisted frontier state.
- **Principle:** "Fail visibly, never silently … missing upstreams … recorded, never silently truncated." — A downstream whose upstream has no registry entry is reported as `dangling-upstream`, never dropped.
- **Principle:** "Backend- and tooling-agnostic by contract." — Edges/entities are read through the EntitySource interface, never a concrete backend.

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| Edge derivation | Build `depends_on` edges from each entity's `upstreams`; attach `required_upstream_phase` | medium |
| Readiness gate | An entity's next phase is ready iff predecessor reached AND every upstream ≥ required phase | medium |
| `phase_ready` | Emit the dispatchable `(entity, next_phase)` frontier as JSON | small |
| `phase_blocked` | Emit not-ready entities + classified reason | medium |
| `phase_backlog` | Emit remaining phase chain per entity (critical-path length) | small |
| Cycle detection | Detect dependency cycles; fail with named error | small |
| Tests | ready/blocked/backlog/dangling/cycle cases; **fixture-target** (stg_* → order_summary) | medium |

## Visual Expectations

Not applicable — CLI/library capability, no UI.

## Acceptance Criteria

- [ ] `depends_on` edges are derived from each entity's `upstreams`, each tagged with the `required_upstream_phase` (contract `dependencies.default_required_upstream_phase`, overridable per edge).
- [ ] `phase_ready` returns exactly the `(entity, next_phase)` tuples whose predecessor phase is reached AND every upstream has reached its `required_upstream_phase`.
- [ ] `phase_blocked` returns each not-ready entity with a reason in `{upstream-not-ready, dangling-upstream, terminal, no-driver}` and the implicated upstream(s).
- [ ] A declared upstream with no registry entry yields a `dangling-upstream` entry in `phase_blocked` — never a silent drop, never an error that aborts the whole frontier.
- [ ] `phase_backlog` returns an entity's ordered remaining phases (current→terminal) and the chain length used for `--optimize` ordering.
- [ ] A dependency cycle is detected and reported as `DEPENDENCY_CYCLE:<entities>` (exit 2), not an infinite loop.
- [ ] All three CLIs are read-only and recompute from disk each call.
- [ ] **Fixture-target (charter contract):** over the `adev-migrations-eval` entity set (staging `stg_customers/orders/products` as upstreams of the `order_summary` mart), with staging not yet landed, `phase_ready` excludes `order_summary`'s gated phase and `phase_blocked` reports it `upstream-not-ready`; once staging reaches the required phase, `order_summary` enters the frontier.
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- The phase contract loads cleanly; `get_phase`/`next_action` are available.
- The EntitySource interface is available (task-backends), or an injected registry for tests.
- All three operations perform no writes.

## Behaviors

- **When** `phase_ready` runs, **then** for each entity it computes the next phase (via `next_action`) and includes the `(entity, next_phase)` tuple iff the predecessor phase is reached AND every `depends_on` upstream has reached its `required_upstream_phase`.
- **When** an entity is at a terminal phase, **then** it is excluded from the frontier (nothing to dispatch).
- **When** an entity's `(entity_type, next_phase)` is `UNRESOLVED`, **then** it is excluded from `phase_ready` and reported in `phase_blocked` with reason `no-driver` (the orchestrator hard-stops on it).
- **When** a downstream's upstream has NOT reached its required phase, **then** `phase_blocked` lists the downstream with reason `upstream-not-ready` and names the blocking upstream(s).
- **When** a declared upstream id has no registry entry, **then** `phase_blocked` lists the downstream with reason `dangling-upstream` and the missing id; the rest of the frontier is unaffected.
- **When** the dependency graph contains a cycle, **then** the CLIs fail with `DEPENDENCY_CYCLE:<entities>` and exit 2.
- **When** `phase_backlog` is given an entity, **then** it returns the ordered list of phases from the current phase (exclusive) to the terminal phase (inclusive) and the count.
- **When** any of the three is called twice with no intervening `stamp`, **then** results are byte-identical (idempotent read).

## Postconditions

- The filesystem is unchanged (read-only).
- `phase_ready` ∪ (`phase_blocked` next-phase entities) ∪ (terminal entities) partitions the entity set — no entity is silently absent.
- On a cycle, no partial frontier is emitted.

## Error Cases

| Condition | Expected Behavior | Error Code |
|-----------|-------------------|------------|
| Dependency cycle | Fail fast, no partial frontier | `DEPENDENCY_CYCLE` (exit 2) |
| Dangling upstream (no registry entry) | Report in `phase_blocked`, continue | (reason `dangling-upstream`, exit 0) |
| Unresolved driver for an entity's next phase | Report in `phase_blocked` | (reason `no-driver`, exit 0) |
| EntitySource unavailable | Fail fast | `ENTITY_SOURCE_UNAVAILABLE` (exit 2) |
| Contract / log path escape | Reject before read | `PATH_ESCAPE` (exit 2) |
