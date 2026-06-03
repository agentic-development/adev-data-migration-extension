---
name: migrate-orchestrate
description: "State-machine driver for data-pipeline migrations. Walks each migration entity through its phase enum by dispatching the engine-resolved per-phase driver — cli direct, skill/specialist via a fresh subagent, pipeline macro-expanded into the adev sub-pipeline — and never does a phase's work itself. Reads the readiness frontier fresh every turn, probes before dispatch, records by re-reading state, projects to the task backend, and re-invokes itself. Idempotent, resumable, and --dry-run-safe. Use after migrate-bootstrap to advance a charter's entities."
---

# migrate-orchestrate

**Announce at start:** When invoked, announce: `migrate-orchestrate: driving <charter|entity> — frontier → next_action → probe → dispatch → record → project.`

`migrate-orchestrate` is the **state-machine driver** that advances a charter's
migration entities — the entities [`migrate-bootstrap`](../migrate-bootstrap/SKILL.md)
seeded — through their phase enums. Each turn it reads the readiness frontier fresh, and
for each dispatchable `(entity, phase)` it resolves the engine-bound driver, **probes
before dispatching**, dispatches **by `driver_kind`**, records the result by **re-reading
state**, projects phase-status + edges to the task backend, and re-invokes itself. It is
idempotent and resumable; there is no orchestrator-private state.

## Delegation-Only Contract

This skill is a **coordinator** (constitution Principle 1). For each `(entity, phase)` it
dispatches the named driver the engine resolves and **never does a phase's work itself**:

- It **never improvises** a generic-agent path that bypasses the driver chain.
- On an **unresolved** driver (`next_action` `status: unresolved`) it **hard-stops** that
  entity with `DRIVER_NOT_FOUND` (**exit 3**) — it never invents a fallback.
- A `cli` driver is run **directly** (a deterministic gate — not a delegation violation);
  `skill` / `specialist` drivers dispatch a **fresh subagent** that invokes the skill or
  adopts the role; a `pipeline` driver is **macro-expanded** (below).

> **Engine reconciliation (authoritative):** the spec's error table shows the
> unresolved-driver hard-stop as `exit 2`, but the already-built, validated engine
> `next_action.py` uses `EXIT_UNRESOLVED = 3`. The engine is the source of truth — this
> skill aligns to **exit 3** for the unresolved-driver hard-stop. The engine is not changed.

The deterministic decision logic (frontier→dispatch-set computation, probe-before-dispatch
skip, driver-kind routing, record-by-re-read reconciliation including `STAMP_MISSING`,
prompt sanitization + path validation, macro sub-step resolution, parallel scheduling,
loop-stop detection, JSON-summary shaping) lives in the stdlib-first helper
[`orchestrate.py`](./orchestrate.py) so the behavioral contract is unit-testable
independent of this prose. The helper **decides**; this prose **acts** (runs the CLIs,
dispatches the subagents). The engine CLIs and the task-backends (`EntitySource` /
`StatusSink`) are already implemented and validated — new consumers supply project drivers
and a backend; they do not edit the engine.

## Invocation Modes

```
/migrate-orchestrate --charter <m>          # drive every entity under the charter
/migrate-orchestrate --entity <id>          # drive one entity
/migrate-orchestrate --resume [...]         # idempotent continue from disk + backend
/migrate-orchestrate --until <PHASE>        # stop each entity at a target phase
/migrate-orchestrate --max-parallel <N>     # concurrency cap (default min(8, cores-2))
/migrate-orchestrate --dry-run [...]        # print frontier + resolved drivers; dispatch nothing
```

- `--charter <m>` — drive every entity registered under the charter.
- `--entity <id>` — drive a single `<entity_type>:<slug>`.
- `--resume` — continue from the current disk + backend state (the default behavior; there
  is no in-memory carry-over — re-reading the lifecycle log + backend is the only truth).
- `--until <PHASE>` — stop each entity once its next phase would pass the target phase.
- `--max-parallel <N>` — cap concurrent dispatches this turn; default `min(8, cores-2)`,
  floored at 1, gated by the dependency graph.
- `--dry-run` — read-only: print the frontier and the driver each ready tuple would
  dispatch; dispatch nothing (`dispatched: 0`, `dry_run: true`).

## The Per-Turn Loop

Every turn (re-read everything fresh — Principle 2, "disk + backend are the only truth"):

1. **Read the frontier fresh.** Run `phase_ready` (and `phase_blocked`) and parse the JSON.
   The frontier is the single source of truth — never a cached prior frontier. An empty
   frontier for a charter that should have entities → **stop** and direct the operator to
   `/migrate-bootstrap`.
2. **Compute the dispatch set.** `orchestrate.compute_dispatch_set(...)` excludes blocked
   tuples and tuples whose dependency-graph upstream is unsatisfied, then caps the set at
   `--max-parallel` (gated by `dependency_graph`). `--until` drops units past the target
   phase.
3. **Resolve the driver.** For each unit, run `next_action`. `orchestrate.classify_next_action`
   maps the result: `ready` → dispatch; `terminal` → done; `unresolved` → **hard-stop**
   `DRIVER_NOT_FOUND` (exit 3) for that entity.
4. **Probe before dispatch.** Run `probe_phase`. If `orchestrate.should_skip_for_probe`
   holds (the phase is already reached), **stamp** the phase and **skip** the dispatch.
5. **Dispatch by `driver_kind`.** `orchestrate.plan_dispatch` returns the descriptor:
   - `cli` → run the argv **directly** with `shell=False`.
   - `skill` / `specialist` → dispatch a **fresh subagent** that invokes the named skill /
     adopts the role to do the one phase and stamp it.
   - `pipeline` → **macro-expand** (below).
   Before embedding any entity-derived value in a subagent prompt, sanitize it with
   `orchestrate.sanitize_for_prompt` / `sanitize_dispatch_fields`, and validate every
   dispatch path with `orchestrate.validate_dispatch_path` (reject `..` / escapes /
   symlinks → `PATH_ESCAPE`).
6. **Record by re-reading.** Never trust a subagent's `done` claim. Re-read `get_phase` /
   `probe_phase` and reconcile with `orchestrate.reconcile_after_dispatch`. A claimed-done
   phase that did not advance is a `STAMP_MISSING`: re-dispatch **once**, then mark the
   entity **blocked**.
7. **Project to the backend.** Run `project_status` (the `StatusSink` projection;
   `orchestrate.project_status_descriptor` shapes the call) to mirror phase-status + edges.
8. **Loop control.** `orchestrate.should_continue` re-invokes `--resume` only while progress
   was made **and** the frontier is non-empty. A turn that advances zero entities with all
   remaining blocked **stops** with `orchestrate.loop_stop_report` (no infinite resume).

## Pipeline Macro-Expansion

A `pipeline` driver expands the phase into the fixed adev sub-pipeline
`/adev:specify → /adev:review-specs → /adev:plan → /adev:route → /adev:implement → /adev:validate`,
advanced **one sub-step per turn** (the step `next_action`'s `macro_next` names):

- `orchestrate.next_macro_substep(recorded, available)` returns the single next adev step,
  **skipping `route`** when it is absent for the entity, and never re-emitting a completed
  step (resumable). Each completed sub-step is recorded as a `<phase>/<step>` macro
  sub-event — read fresh each turn, so a re-run resumes at `macro_next` and never re-runs a
  completed adev step (the adev skills are themselves idempotent/resumable).
- `orchestrate.macro_decision(macro_next, probe_result, last_substep_failed)` decides:
  `dispatch_substep` (a step is pending — dispatch it as a fresh subagent invoking that adev
  skill), `stamp_phase` (every sub-step recorded **and** the phase probe holds — stamp the
  macro phase reached), `await_probe` (recorded but the probe does not yet hold — do not
  stamp), or `blocked_at(step)` (a sub-step's adev skill BLOCKED/FAILED — the macro phase is
  blocked at that step, resumable at `macro_next`). `/adev:specify` authors the entity's
  spec from the discover/lineage artifacts; `/adev:implement` builds the target artifact
  under TDD; `/adev:review-specs` and `/adev:validate` are **gate** sub-steps.

## Driver Dispatch, Path Safety, and Prompt Sanitization

Every dispatch path is validated as a project-root descendant **before** dispatch: a path
with `..`, an absolute escape, or an unresolved symlink is rejected with `PATH_ESCAPE`
(`orchestrate.validate_dispatch_path`, delegating to the engine's `path_safety`).
Entity-derived values (entity id, phase name, driver path) are **sanitized/escaped** before
interpolation into any subagent prompt — no raw source-derived string is interpolated
verbatim (prevents prompt injection from a malicious/corrupt source entity name). Dispatch
prompts, evidence, and commits reference any credential by **environment-variable name
only** (Principle 4) — never an inlined token, cookie, or auth-header literal
(`orchestrate.is_credential_reference_safe` flags a literal). The orchestrator injects **no
AI-attribution trailers** into any commit, PR, or phase evidence a dispatched driver
produces (Principle 5).

## Idempotency

Disk + backend are the only truth (Principle 2). There is no orchestrator-private state:
phase state is read every turn from the lifecycle log + task backend. Re-running on a
**fully-migrated** entity dispatches **zero** subagents (every probe already holds → stamp +
skip). Resuming a **blocked** entity re-dispatches only the blocked phase. The run is
crash-safe: the append-only lifecycle log + backend are re-read fresh each turn, so a re-run
after an interruption resumes from the current state, never from in-memory carry-over. A
partially-run `pipeline` macro resumes at `macro_next` and never re-runs a completed adev
step.

## --dry-run

`--dry-run` is read-only and dispatch-free: it reads the frontier and prints, for each
ready tuple, the driver that **would** be dispatched (`orchestrate.dry_run_plan`), with
`dispatched: 0` and `dry_run: true`. It writes no lifecycle stamp, dispatches no subagent,
runs no `cli` driver, and projects nothing. Use it to preview the frontier and the resolved
drivers before a real run.

## Structured JSON Summary

On completion (or at the end of a turn) the skill emits a single JSON object
(`orchestrate.summary`):

```json
{
  "advanced": [],
  "skipped": [],
  "blocked": [],
  "dispatched": 0,
  "dry_run": false,
  "counts": { "advanced": 0, "skipped": 0, "blocked": 0 }
}
```

`advanced` are entities that advanced a phase, `skipped` are phases whose probe already held
(stamped, not dispatched), `blocked` are entity+reason records (every exclusion visible —
Principle 6), and `dispatched` is the dispatch count (`0` under `--dry-run`).

## Handoff

`migrate-orchestrate` is invoked **after** `migrate-bootstrap` has seeded the charter's
entities + edges. The handoff is **disk + backend state only** — there is no in-memory
passing from bootstrap. If `phase_ready` is empty for a charter that should have entities,
the skill stops and directs the operator back to:

```
/migrate-bootstrap --charter <m>
```

## Error Cases

| Condition | Behavior | Error Code / State |
|-----------|----------|--------------------|
| `next_action` `unresolved` | Hard-stop that entity; never a fabricated fallback | `DRIVER_NOT_FOUND` (exit 3) |
| Empty frontier for a charter that should have entities | Stop; direct to `/migrate-bootstrap` | (reported) |
| Subagent claims done but state did not advance | Re-dispatch once, then block | `STAMP_MISSING` |
| All remaining entities blocked, zero advanced | Stop with the blocked report | (no resume loop) |
| Dispatch path escapes project root | Reject before dispatch | `PATH_ESCAPE` (exit 2) |
| Unrecognized `driver_kind` | Reject; never a generic fallback | `DispatchError` |
| `pipeline` macro sub-step (adev skill) fails | Mark the macro phase blocked at that sub-step; resumable at `macro_next` | (blocked) |
