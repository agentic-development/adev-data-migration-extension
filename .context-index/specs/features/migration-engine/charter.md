---
status: approved
kind: feature
domain: software
revision: 6
updated: 2026-06-23
---

# Feature Charter: migration-engine

## Business Intent

The migration-engine is the generic, project-agnostic core that drives many data-pipeline
migration entities through an ordered phase state machine. It exists so any migration project can
resume-safely coordinate work across pipelines without re-implementing readiness-frontier,
idempotency, probe, and driver-resolution logic. The engine reads truth from disk and a task
backend **every turn**, resolves each entity's next phase to a **named driver**, and never performs
phase work itself — making it the load-bearing contract the `migrate-bootstrap` /
`migrate-orchestrate` skills and any consumer project build on.

## Scope and Boundaries

### In Scope

- **The phase-contract format** (`migration-phases.yaml`): entity types, per-type **ordered phase
  enums**, each phase's declared **source-of-truth probe**, and the `SKILL_BY_PHASE` map binding
  each `(entity_type, phase)` to a **driver** + `driver_kind`.
- **Deterministic read CLIs** over the contract + lifecycle logs: `next_action` (next phase +
  resolved driver for an entity), `get_phase` (current phase), `probe_phase` (is phase P reached),
  `phase_ready` (cross-entity dispatchable frontier), `phase_blocked` (blocked set + reason),
  `phase_backlog` (remaining chain / critical path).
- **The append-only lifecycle log format** (per-entity JSONL) and the single-writer **`stamp`**
  operation that records one phase transition.
- **Cross-entity dependency model**: `depends_on` edges derived from declared upstreams, and the
  readiness gate that holds a downstream phase until its upstream reaches the required phase.
- **Driver resolution semantics**: exactly one driver per `(entity_type, phase)` or `UNRESOLVED`
  (a hard-stop); contract `driver.kind ∈ {cli, specialist, skill, pipeline}` (the runtime resolver may additionally return `UNRESOLVED`). The kinds are vendor-neutral — `skill` is "a subagent invokes a named skill/slash-command" and `pipeline` is "a macro phase expands into a chain of skills run as one unit"; the contract never names a specific framework.
- **A reference `migration-phases.yaml` for the `adev-migrations-eval` fixture** (legacy →
  dbt+DuckDB) shipped as the canonical contract test case every engine CLI is exercised against
  (`fixtures/adev-migrations-eval`). It is a test artifact, not consumer-facing engine code.

### Out of Scope

- **The task-backend implementation** — owned by the `task-backends` module; the engine depends on
  its interface only.
- **The orchestration skills** (`migrate-bootstrap`, `migrate-orchestrate`) — separate module; they
  consume the engine's CLIs.
- **Any concrete driver** (source enumeration, lineage derivation, artifact generation, CI gating,
  phase probes) — these are **project-supplied extension points** the engine resolves but never
  implements.
- **Source-system, cloud, target-framework, or vendor specifics** (no ADF/Databricks/beads/etc.).
- **Macro-phase (nested sub-pipeline) expansion** — deferred (see Deferred Capabilities).

### Dependencies

| Dependency | Type | Description |
|-----------|------|-------------|
| task-backends | internal module | Interface to write (project) and read phase status and dependency edges for the chosen backend. |
| adev lifecycle-state convention | shared library | Per-entity JSONL event-log placement/format under `.context-index/lifecycle-state/`. |
| consumer phase contract + drivers | external (project-supplied) | The `migration-phases.yaml` a consumer authors and the drivers its `SKILL_BY_PHASE` names. |
| adev-migrations-eval fixture | test fixture (submodule) | Canonical legacy → dbt+DuckDB phase contract and real entities every Live Spec is verified against (`fixtures/adev-migrations-eval`). |

## Domain Model

### Entities

| Entity | Description | Key Attributes |
|--------|-------------|----------------|
| Entity | A single migration unit (e.g. one pipeline) | `id` (`<entity_type>:<slug>`), `entity_type`, `current_phase`, `upstreams[]` |
| EntityType | A class of entity with its own lifecycle | `name`, ordered `phases[]`, per-phase `probe`, driver bindings |
| Phase | A named state in an entity type's enum | `name`, `index` (order), `probe`, `driver_ref` |
| Driver | The named handler bound to `(entity_type, phase)` | `name`, `driver_kind`, `command` |
| PhaseTransitionEvent | One append-only lifecycle-log record | `ts`, `entity`, `from`, `to`, `evidence?`, `blocker_reason?` |
| DependencyEdge | A `depends_on` relation between entities | `from` (downstream), `to` (upstream), `required_upstream_phase` |
| Frontier | The set of dispatchable `(entity, next_phase)` tuples now | derived, not stored |

### Relationships

- An **EntityType** owns an ordered list of **Phases**; each Phase binds to exactly one **Driver**
  via `SKILL_BY_PHASE`.
- An **Entity** is an instance of an EntityType; its `current_phase` is derived from the last
  entity-filtered **PhaseTransitionEvent**.
- **DependencyEdges** gate the **Frontier**: a downstream phase is not ready until its upstream
  reaches `required_upstream_phase`.

### Invariants

- **Disk + backend are the only state.** The engine holds no private state across invocations;
  every read recomputes from the lifecycle log + contract + backend. (Principle 2)
- **Single writer per derived state.** Phase transitions are written only by `stamp`; backend
  status/edges only by the backend projector. No out-of-band edits.
- **Probe-respecting idempotency.** A phase whose source-of-truth probe already holds is never
  re-run; current-phase reads are filtered by the exact entity id.
- **Total driver resolution.** Every `(entity_type, phase)` resolves to exactly one driver or
  `UNRESOLVED`; on `UNRESOLVED` the engine hard-stops and never invents a fallback. (Principle 1)
- **Ordered transitions.** Phase enums are totally ordered; a transition advances to the contract's
  successor phase or records a blocker — never skips.
- **Uniform exit codes (engine-wide).** Every engine CLI uses the same code space:
  `0` = success / affirmative (reached, `ready`, `terminal`, `done`, idempotent no-op);
  `1` = a *determinable negative* result (a probe that ran and found the phase not reached);
  `2` = a *fail-fast error* — exactly one named error code on stderr, no partial output (validation,
  parse, `PATH_ESCAPE`, append, `*_UNAVAILABLE`, oversize, cycle);
  `3` = an *undeterminable / unresolved stop* the caller MUST branch on, never conflated with a `1`
  negative (driver `unresolved`; probe `not-probeable`). `1` and `3` are distinct by construction.
- **Tolerated faults are counted and surfaced, never silently dropped.** Any fault a read tolerates
  and continues past — a corrupt historical log line, a dangling upstream, a per-entity unresolved
  driver — is recorded in the command's structured JSON output as a **counted, listed** item
  (`skipped[]`, `dangling_upstreams[]`, `no_driver[]`, …) and emits a warning; the *operation* may
  still exit `0`, but the surfaced counts make every tolerated fault visible. No tolerated fault is a
  bare silent skip. (Principle 6)

## Capability Map

| Capability | Description | Priority | Milestone | Status |
|-----------|-------------|----------|-----------|--------|
| Phase-contract loader & validator | Parse + validate `migration-phases.yaml` (entity types, ordered phases, probes, `SKILL_BY_PHASE`); fail fast naming the missing/invalid field | must-have | v1 | implemented |
| `next_action` resolver | For an entity return `{current_phase, next_phase, driver, driver_kind, command}`; `UNRESOLVED` → exit 3 | must-have | v1 | validated |
| `get_phase` reader | Entity-filtered current phase from the per-entity JSONL | must-have | v1 | validated |
| `probe_phase` runner | Execute a phase's declared source-of-truth probe; report reached / not-reached | must-have | v1 | validated |
| `stamp` writer | Append one phase-transition event (single writer); atomic append | must-have | v1 | validated |
| `phase_ready` frontier | Cross-entity dispatchable frontier as structured JSON | must-have | v1 | implemented |
| `phase_blocked` classifier | Blocked set with reason classification (dependency / external / validation) | must-have | v1 | implemented |
| Dependency-edge derivation + readiness gate | Derive `depends_on` from declared upstreams; gate downstream readiness on upstream phase | must-have | v1 | implemented |
| `phase_backlog` / critical-path | Remaining chain per entity; ordering input for `--optimize` | should-have | v1 | implemented |
| Backend status projection | Project phase status + dependency edges through the `task-backends` interface | must-have | v1 | validated |
| Macro-phase (`pipeline`) resolution | `next_action` resolves a `pipeline`-kind phase to its next adev sub-step (for resumable macro expansion by the orchestrator) | must-have | v1 | validated |
| Path-safety guard | Reject `..`, absolute escapes, and unresolved symlinks on every contract/log/arg path | must-have | v1 | implemented |
| Engine reads topology from the inventory store | Source the entity set + upstreams from the `engine/inventory` store via an `InventoryStoreSource` (EntitySource impl); task backend demoted to projection sink | must-have | v1 | implemented |

## Deferred Capabilities

| Capability | Reason | Target Milestone | Depends On |
|-----------|--------|------------------|------------|
| Live source-probe verification | Live connectivity checks (e.g. cloud filesystem listing) are project-specific driver concerns, not engine core | — (consumer driver) | — |
| `--optimize` critical-path scheduler | Ordering within the concurrency cap is a refinement over the correct unordered frontier | v2 | `phase_backlog` / critical-path |

## Interface Contracts

### Exposed APIs

| Interface | Type | Description |
|-----------|------|-------------|
| `migration-phases.yaml` | contract / file format | The phase-contract a consumer authors: entity types, ordered phases, probes, `SKILL_BY_PHASE`. |
| `next_action` | CLI | Next phase + resolved driver for an entity (`UNRESOLVED` → exit 3). |
| `get_phase` / `probe_phase` | CLI | Current-phase read; phase-reached probe. |
| `phase_ready` / `phase_blocked` / `phase_backlog` | CLI | Cross-entity frontier; blocked set + reason; remaining chain. |
| `stamp` | CLI | Single-writer append of one phase transition. |
| `SKILL_BY_PHASE` | contract map | `(entity_type, phase)` → `{driver, driver_kind, command}`. |

### Consumed APIs

| Interface | Source Module | Description |
|-----------|---------------|-------------|
| task-backend interface | task-backends | Write (project) and read phase status and `depends_on` edges for the chosen backend. |
| lifecycle JSONL convention | adev (shared) | Per-entity event-log location/format under `.context-index/lifecycle-state/`. |
| project drivers | consumer `SKILL_BY_PHASE` | Drivers the engine resolves and hands to the orchestrator; the engine never implements them. |

## Quality Attributes

| Attribute | Requirement |
|-----------|-------------|
| Performance | Frontier and `next_action` reads are linear in an entity's event count; **no network in the core**; sub-second over hundreds of entities. |
| Portability | Zero project-specific assumptions; stdlib-only Python; behavior fully driven by the consumer's contract. |
| Idempotency / Resumability | Re-running is a no-op when probes already hold; resume from any phase or blocked point with no private state to corrupt. |
| Observability | Every transition and blocker is recorded in append-only JSONL; all CLIs emit a structured JSON summary on stdout. |
| Security | Path containment (reject `..` / absolute escapes / symlink escapes); credentials referenced by env-var name only; no secret material in logs or evidence. |
| Testability | Every CLI is a pure function of (contract + logs + backend), exercised with synthetic logs and a contract fixture. |
| **Fixture-target verification (charter-level, inherited by ALL specs)** | **Every Live Spec under this charter MUST include at least one acceptance check executed against the `adev-migrations-eval` fixture's reference legacy → dbt+DuckDB phase contract** (`fixtures/adev-migrations-eval`) — e.g. the engine's frontier / `next_action` / `probe` / `stamp` behavior produces the correct result over the fixture's real legacy-config → dbt-model entities. This is a non-negotiable testing contract that downstream `/adev:specify` and `/adev:plan` propagate into every spec and task; a spec without a fixture-target check is incomplete. Synthetic-log and contract-fixture unit tests remain required in addition (they are not a substitute). |
