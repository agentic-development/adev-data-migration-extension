---
status: approved
kind: feature
domain: software
revision: 6
updated: 2026-06-23
---

# Feature Charter: migration-skills

## Business Intent

migration-skills is the **operator-facing orchestration layer** — the two skills that actually run a
migration on top of the engine and backends: **`migrate-bootstrap`** (the set-level scaffolder that
brings a charter's entities into existence) and **`migrate-orchestrate`** (the state-machine driver
that walks each entity through its phase enum). They are the generalization of the origin engagement's skill pair: the
bootstrap does the shallow set-level work (enumerate → lineage → inventory → register entities+edges);
the orchestrate drives the phase enum by dispatching the named per-phase driver and **never doing the
phase work itself**. Both are idempotent and resume from disk + backend state.

## Scope and Boundaries

### In Scope

- **`migrate-bootstrap`**: for a charter, run enumerate (project source-enumeration driver) → derive
  lineage (project driver) → write inventory/topology → **register entities + `depends_on` edges via
  the task-backends `EntityRegistrar`**; idempotent; `--dry-run`; `--limit N` / `--pipelines <subset>`
  (subset scopes ALL stages); reports dropped tail + dangling upstreams; prints the
  `/migrate-orchestrate` handoff.
- **`migrate-orchestrate`**: readiness-frontier dispatch loop — `phase_ready` → per `(entity, phase)`
  `next_action` → **dispatch by `driver_kind`** (`cli` run directly; `skill`/`specialist` via a fresh
  subagent; `pipeline` macro-expanded) → record by re-reading state (`probe_phase`/`get_phase`, never
  the subagent's claim) → project to backend (`StatusSink`) → re-invoke; idempotent; `--resume`,
  `--until <PHASE>`, `--max-parallel`, `--dry-run`; parallel by the dependency graph.
- The **driver-kind dispatch policy** and the **delegation protocol** (coordinator-only).
- The **bootstrap → orchestrate handoff** (disk + backend state only).

### Out of Scope

- The engine CLIs and the state machine (`migration-engine` owns `next_action`/frontier/stamp/probe).
- The backend adapters (`task-backends`).
- **Every concrete driver** — source enumeration, lineage derivation, artifact generation, CI, phase
  probes — these are **project-supplied extension points** named in the consumer's `SKILL_BY_PHASE`;
  the skills dispatch them but never implement them.
- The phase contract authoring (`phase-contract-core`).

### Dependencies

| Dependency | Type | Description |
|-----------|------|-------------|
| migration-engine | internal module | The CLIs the skills call: `next_action`, `phase_ready`, `phase_blocked`, `phase_backlog`, `get_phase`, `probe_phase`, `stamp`. |
| task-backends | internal module | `EntityRegistrar` (bootstrap registers entities+edges), `EntitySource`/`StatusSink` (orchestrate reads/projects). |
| project drivers | external (project-supplied) | source-enumeration, lineage, artifact-generation, CI, probe drivers named in `SKILL_BY_PHASE`. |
| Agent / Skill tools | harness | The orchestrator dispatches subagents that invoke skills/specialists. |

## Domain Model

### Entities

| Entity | Description | Key Attributes |
|--------|-------------|----------------|
| Skill | One of the two operator commands | `name` (`migrate-bootstrap`\|`migrate-orchestrate`), invocation modes |
| DispatchUnit | A `(entity, phase)` the orchestrator advances this turn | `entity`, `next_phase`, `driver`, `driver_kind` |
| Driver | The resolved handler the unit is dispatched to (from the engine's `SKILL_BY_PHASE`) | `name`, `driver_kind` (`cli`\|`specialist`\|`skill`\|`pipeline`), `command` |
| Frontier | The set of dispatchable units now | derived from `phase_ready` |
| Handoff | The bootstrap→orchestrate transition | charter, seeded entity count, command |

### Relationships

- `migrate-bootstrap` **produces** the entities + edges that `migrate-orchestrate` later drives; the
  handoff is disk + backend state, never in-memory passing.
- The orchestrator maps each **DispatchUnit** to a driver via the engine's `next_action`, then
  dispatches by `driver_kind`.

### Invariants

- **Delegation-only.** The orchestrator coordinates: it resolves and dispatches the named driver and
  **never runs a phase's work itself** (no generic-agent improvisation). (Principle 1)
- **Disk + backend are the only truth.** Both skills re-read state every turn; re-running is
  idempotent and resumes from any phase/blocked point. **Probe before dispatch**; trust a re-read of
  state, never a subagent's `done` claim. (Principle 2)
- **Credentials by name only** in dispatch prompts; **no AI-attribution** in any commit/PR/evidence
  the dispatched drivers produce. (Principles 4, 5)
- **Fail visibly.** Dropped tails, dangling upstreams, blocked phases, `DRIVER_NOT_FOUND` are recorded
  and surfaced, never silently dropped; an unresolved driver is a hard-stop. (Principle 6)

## Capability Map

| Capability | Description | Priority | Milestone | Status |
|-----------|-------------|----------|-----------|--------|
| `migrate-bootstrap` skill | enumerate → lineage → inventory → register entities+edges; idempotent; subset scoping; handoff | must-have | v1 | validated |
| `migrate-orchestrate` skill | readiness-frontier dispatch loop; record-by-re-read; project to backend; re-invoke | must-have | v1 | validated |
| Driver-kind dispatch policy | `cli` direct; `skill`/`specialist` via subagent; `pipeline` macro-expand; `UNRESOLVED` hard-stop | must-have | v1 | validated |
| Idempotency + resume/until/dry-run modes | resume from any phase; stop at a phase; read-only plan | must-have | v1 | validated |
| Parallel dispatch by dependency graph | advance independent units up to `--max-parallel` | should-have | v1 | validated |
| Bootstrap→orchestrate handoff | verify seeded entities; print the exact handoff command | must-have | v1 | validated |
| Bootstrap writes inventory store | upsert carried entities into the `engine/inventory` store (JSONL truth + DB) as source of truth before the task-backend projection; subset-safe; idempotent; `--dry-run` | must-have | v1 | implemented |
| `pipeline` macro dispatch | Expand a `pipeline` phase into the adev sub-pipeline `/adev:specify → /adev:review-specs → /adev:plan → /adev:route → /adev:implement → /adev:validate`; one sub-step per turn; resumable; stamp the phase on completion | must-have | v1 | implemented |

## Deferred Capabilities

| Capability | Reason | Target Milestone | Depends On |
|-----------|--------|------------------|------------|
| `--optimize` critical-path ordering | Refinement over the correct unordered frontier | v2 | engine `phase_backlog` |

## Interface Contracts

### Exposed APIs

| Interface | Type | Description |
|-----------|------|-------------|
| `/migrate-bootstrap` | skill (SKILL.md) | Set-level scaffolder; invocation modes + handoff. |
| `/migrate-orchestrate` | skill (SKILL.md) | State-machine driver; frontier dispatch loop. |

### Consumed APIs

| Interface | Source Module | Description |
|-----------|---------------|-------------|
| engine CLIs | migration-engine | `next_action` / `phase_ready` / `phase_blocked` / `phase_backlog` / `get_phase` / `probe_phase` / `stamp`. |
| `EntityRegistrar` / `EntitySource` / `StatusSink` | task-backends | register entities+edges; read registry; project status. |
| `SKILL_BY_PHASE` drivers | project-supplied | the per-phase drivers the orchestrator dispatches. |

## Quality Attributes

| Attribute | Requirement |
|-----------|-------------|
| Delegation purity | Zero phase-work inlined in the orchestrator; every work phase is a dispatched driver. |
| Idempotency / Resumability | Re-running a fully-migrated entity dispatches zero subagents; resume re-dispatches only the blocked phase. |
| Parallelism | Independent units advance concurrently up to the cap, gated by the dependency graph. |
| Security | Credentials by env-var name in prompts; dispatch paths validated within project root. |
| Provenance | No AI-attribution trailers injected by the orchestrator into evidence/commits. |
| **Fixture-target verification (charter-level, inherited by ALL specs)** | **Every Live Spec MUST include an acceptance check that drives the `adev-migrations-eval` fixture** (`fixtures/adev-migrations-eval`) — bootstrap registers its legacy→dbt entities + `stg_*→order_summary` edges; orchestrate advances at least one entity a phase via a dispatched driver. Non-negotiable; propagated by `/adev:specify` + `/adev:plan`. |
