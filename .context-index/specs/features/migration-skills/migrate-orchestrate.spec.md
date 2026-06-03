# Live Spec: migrate-orchestrate skill

<!-- Live Spec within the migration-skills charter.
     Parent Charter: .context-index/specs/features/migration-skills/charter.md -->

---
charter: migration-skills
kind: skill
status: review-passed
risk_level: high
milestone: v1
revision: 2
charter-revision: 2
created: 2026-06-03
updated: 2026-06-03
---

## Behavioral Contract

`migrate-orchestrate` is the **state-machine driver**. Given a charter or entity, it walks each
migration entity through its phase enum by **dispatching the named per-phase driver** the engine
resolves — and **never doing the phase work itself**. Each turn it reads the readiness frontier
(`phase_ready`), and for each dispatchable `(entity, phase)` resolves the driver (`next_action`),
**probes before dispatching**, dispatches **by `driver_kind`**, records the result by **re-reading
state** (`probe_phase`/`get_phase` — never the subagent's claim), projects status to the backend
(`StatusSink`), and re-invokes itself. It is idempotent and resumable; there is no orchestrator-private
state. It dispatches independent units in parallel by the dependency graph.

## Invocation Modes

```
/migrate-orchestrate --charter <m>          # drive every entity under the charter
/migrate-orchestrate --entity <id>          # drive one entity
/migrate-orchestrate --resume [...]         # idempotent continue
/migrate-orchestrate --until <PHASE>        # stop each entity at a target phase
/migrate-orchestrate --max-parallel <N>     # concurrency cap (default min(8, cores-2))
/migrate-orchestrate --dry-run [...]        # print frontier + resolved drivers; dispatch nothing
```

## System Constitution Reference

- **Principle:** "Delegation-only orchestration … dispatch the named driver from `SKILL_BY_PHASE`; never run a phase's work itself; on `UNRESOLVED` hard-stop, never invent a fallback." — the core of this skill.
- **Principle:** "Disk + backend are the only truth … probe before dispatch; trust a re-read, never a subagent's `done` claim." — record by re-reading `get_phase`/`probe_phase`.
- **Principle:** "Credentials by name only" in dispatch prompts; **path validation** pre-dispatch (reject `..`/escapes).
- **Principle:** "No AI-attribution" in any commit/PR/evidence dispatched drivers produce.
- **Principle:** "Fail visibly" — blocked/`DRIVER_NOT_FOUND`/no-progress are recorded; no infinite resume loop.

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| Frontier read | `phase_ready` (+ `phase_blocked`) fresh each turn | small |
| Probe-before-dispatch | run the phase probe; stamp + skip if already satisfied | medium |
| Driver-kind dispatch | `cli` direct; `skill`/`specialist` via fresh subagent (Skill/role); `pipeline` deferred v2 | large |
| Record-by-re-read | confirm advance via `get_phase`/`probe_phase`; `STAMP_MISSING` handling | medium |
| Backend projection | `StatusSink` project phase-status + edges each turn | small |
| Parallel dispatch | up to `--max-parallel`, gated by the dependency graph | medium |
| Loop control | re-invoke `--resume` on progress; stop when all done/blocked (no infinite loop) | small |
| Tests | dry-run, idempotency/resume, DRIVER_NOT_FOUND hard-stop; **fixture-target** | large |

## Acceptance Criteria

- [ ] Each turn reads `phase_ready` fresh (never from memory) and dispatches at most one frontier per turn, then re-invokes `--resume`.
- [ ] For each `(entity, phase)`, `next_action` resolves the driver; **probe-before-dispatch** stamps + skips a phase whose probe already holds (no needless dispatch).
- [ ] Dispatch is **by `driver_kind`**: `cli` run directly; `skill`/`specialist` via a fresh subagent that invokes the skill / adopts the role; `pipeline` is deferred to v2 (recorded, not improvised).
- [ ] `next_action` `UNRESOLVED` → **hard-stop** `DRIVER_NOT_FOUND` for that entity; never a fabricated fallback driver.
- [ ] The result is recorded by **re-reading** `get_phase`/`probe_phase` — never the subagent's `done` claim; a `STAMP_MISSING` (subagent claims done but state didn't advance) is re-dispatched once then marked blocked.
- [ ] Dispatch prompts reference credentials by **env-var name** only; every path passed to a subagent is validated within the project root (reject `..`/escapes) before dispatch.
- [ ] **Entity-derived values** (entity id, phase name, driver path) embedded in a subagent dispatch prompt are **sanitized/escaped** before interpolation — no raw source-derived string is interpolated verbatim (prevents prompt injection from a malicious/corrupt source entity name).
- [ ] Phase status + edges are projected to the backend (`StatusSink`) each turn.
- [ ] Independent units dispatch in parallel up to `--max-parallel`, gated by the dependency graph.
- [ ] The loop re-invokes `--resume` only while progress is made and the frontier is non-empty; when zero entities advance and all remaining are blocked, it **stops** with the blocked report (no infinite loop).
- [ ] `--dry-run` prints the frontier + the driver each ready tuple would dispatch and dispatches nothing; `--until <PHASE>` stops each entity at the target phase.
- [ ] **Fixture-target (charter contract):** against the bootstrapped `adev-migrations-eval` charter, orchestrate advances at least one entity by one phase via a dispatched `cli` driver, records the advance by re-reading state, and projects it to the backend; a re-run on a fully-advanced entity dispatches nothing (idempotent).
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- `migrate-bootstrap` has run for the charter (entities + edges exist in the backend); if `phase_ready` is empty for a charter that should have entities, stop and direct the operator to bootstrap.
- The engine CLIs and the task-backends adapter resolve.
- There is no orchestrator-private state — truth is the lifecycle log + backend, read every turn.

## Behaviors

- **When** a turn begins, **then** it reads `phase_ready` (and `phase_blocked`) fresh and computes the dispatchable set.
- **When** a ready phase's probe already holds, **then** the orchestrator stamps it and skips the dispatch (probe-before-dispatch).
- **When** a `(entity, phase)` resolves to a `cli` driver, **then** the orchestrator runs the CLI directly (deterministic gate — not a delegation violation).
- **When** it resolves to a `skill`/`specialist` driver, **then** the orchestrator dispatches a fresh subagent whose prompt invokes that skill / adopts that role to do the one phase and stamp it.
- **When** `next_action` returns `unresolved`, **then** the orchestrator hard-stops that entity with `DRIVER_NOT_FOUND` and never substitutes a fallback.
- **When** a subagent reports `done`, **then** the orchestrator re-reads `get_phase`/`probe_phase` to confirm; if the phase did not advance it re-dispatches once, then marks the entity blocked (`STAMP_MISSING`).
- **When** a turn completes, **then** it projects phase-status + edges to the backend and, if any entity advanced and the frontier is non-empty, re-invokes `/migrate-orchestrate --resume`.
- **When** a full turn advances zero entities and all remaining are blocked, **then** it stops with the blocked report (no infinite resume).
- **When** `--dry-run`, **then** it prints the frontier + resolved drivers and dispatches nothing.

## Postconditions

- Each driven entity's lifecycle log reflects its advanced phase; the backend mirrors it.
- Re-running on a fully-migrated entity dispatches zero subagents (idempotent); resuming a blocked entity re-dispatches only the blocked phase.
- No orchestrator-private state exists to corrupt; the run is crash-safe (append-only log + backend).

## Error Cases

| Condition | Expected Behavior | Error Code / State |
|-----------|-------------------|--------------------|
| `next_action` `unresolved` | Hard-stop that entity | `DRIVER_NOT_FOUND` (exit 2) |
| Empty frontier for a charter that should have entities | Stop; direct to `/migrate-bootstrap` | (reported) |
| Subagent claims done but state didn't advance | Re-dispatch once, then block | `STAMP_MISSING` |
| All remaining entities blocked | Stop with blocked report | (no resume loop) |
| Dispatch path escapes project root | Reject before dispatch | `PATH_ESCAPE` (exit 2) |
| `pipeline` driver kind encountered (v1) | Record as deferred; do not improvise | (deferred-v2) |
