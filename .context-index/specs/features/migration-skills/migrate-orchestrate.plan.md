<!-- partial_schema: plan@1 -->

# Implementation Plan: migrate-orchestrate skill

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-skills/charter.md
> **Spec:** .context-index/specs/features/migration-skills/migrate-orchestrate.spec.md
> **Review:** PASS (2026-06-03)
> **Platform:** Python 3.11+ (stdlib-first engine/helper), Node.js ≥18 (adev interop), Markdown (SKILL.md); pytest + ruff

**Goal:** Ship the `migrate-orchestrate` SKILL.md plus a stdlib-first, unit-testable orchestration-decision helper that walks each migration entity through its phase enum by dispatching the engine-resolved per-phase driver — never doing a phase's work itself.

**Architecture:** The skill is delegation-only prose (`SKILL.md`) that drives a per-turn loop over the engine CLIs (`phase_ready` → `next_action` → `probe_phase`/`stamp`/`get_phase` → `project_status`) and dispatches drivers by `driver_kind`. Following the `migrate-bootstrap` pattern, the deterministic decision logic (frontier→dispatch-set computation, probe-before-dispatch skip, driver-kind routing, record-by-re-read reconciliation including `STAMP_MISSING`, prompt sanitization + path validation, macro sub-step resolution, parallel scheduling under `--max-parallel`, loop-stop detection, JSON-summary shaping) lives in a stdlib-first helper `orchestrate.py` so the behavioral contract is unit-testable independent of the prose. The engine CLIs and task-backends (`EntitySource`/`StatusSink`) are already implemented and validated; no engine code changes. Note: the authoritative hard-stop exit code for an unresolved driver is the engine's `EXIT_UNRESOLVED = 3` (`next_action.py`), not the `exit 2` mentioned in the spec error table — tasks follow the engine.

---

## File Structure

**Create:**
- `extensions/data-migration/skills/migrate-orchestrate/SKILL.md` — The operator-facing delegation-only orchestrator skill (name+description frontmatter, announce line, invocation modes, Idempotency + --dry-run sections, error table).
- `extensions/data-migration/skills/migrate-orchestrate/__init__.py` — Package marker (mirror `migrate-bootstrap/__init__.py`).
- `extensions/data-migration/skills/migrate-orchestrate/orchestrate.py` — Stdlib-first, unit-testable orchestration-decision helper: frontier→dispatch-set, probe-before-dispatch, driver-kind routing, record-by-re-read reconciliation, prompt sanitization + path validation, macro sub-step resolution, parallel scheduling, loop-stop, JSON-summary.
- `extensions/data-migration/skills/migrate-orchestrate/tests/__init__.py` — Test package marker.
- `extensions/data-migration/skills/migrate-orchestrate/tests/test_frontier.py` — Frontier-read + dispatch-set computation tests.
- `extensions/data-migration/skills/migrate-orchestrate/tests/test_dispatch.py` — Driver-kind routing + probe-before-dispatch + sanitization/path-safety tests.
- `extensions/data-migration/skills/migrate-orchestrate/tests/test_record_reread.py` — Record-by-re-read, STAMP_MISSING, DRIVER_NOT_FOUND hard-stop tests.
- `extensions/data-migration/skills/migrate-orchestrate/tests/test_macro.py` — Pipeline macro-expansion (one sub-step/turn, resumable, route-skipped-when-absent) tests.
- `extensions/data-migration/skills/migrate-orchestrate/tests/test_loop.py` — Parallel scheduling cap, loop-stop (no infinite resume), dry-run, until-phase tests.
- `extensions/data-migration/skills/migrate-orchestrate/tests/test_fixture_target.py` — Charter-mandated fixture-target acceptance: advance one `adev-migrations-eval` entity a phase via a dispatched `cli` driver; idempotent re-run dispatches nothing.

**Modify:**
- `extensions/data-migration/skills/migrate-bootstrap/SKILL.md:11-12` — Update the cross-link to the now-existing `../migrate-orchestrate/SKILL.md` (verify the relative reference resolves).

**Reference (read, do not modify):**
- `extensions/data-migration/skills/migrate-bootstrap/SKILL.md` — Canonical SKILL.md shape: frontmatter, announce line, delegation-only contract, invocation modes, idempotency, --dry-run, JSON summary, error table.
- `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py` — Canonical stdlib-first helper pattern (deterministic logic extracted from prose, JSON-summary shaping).
- `extensions/data-migration/engine/next_action.py` — `next_action` result shape: `status` (`ready`/`terminal`/`unresolved`), `driver`, `driver_kind`, `macro_next`; `EXIT_UNRESOLVED = 3`; the fixed adev macro chain.
- `extensions/data-migration/engine/phase_ready.py` — `phase_ready` frontier output (`{"frontier": [...]}`), `--backend` selector.
- `extensions/data-migration/engine/probe_phase.py`, `engine/get_phase.py`, `engine/stamp.py` — record-by-re-read + stamp surfaces.
- `extensions/data-migration/engine/project_status.py` — `StatusSink` projection CLI (`--backend`).
- `extensions/data-migration/engine/dependency_graph.py`, `engine/phase_blocked.py` — parallel gating + blocked frontier.
- `extensions/data-migration/engine/path_safety.py` — project-root descendant validation (reject `..`/escapes) reused for dispatch-path checks.
- `fixtures/adev-migrations-eval/` — the dogfood fixture target the acceptance test drives.

## Context Packets

### Task 1 Context
- Spec: migrate-orchestrate.spec.md (Behaviors; Acceptance 1, 2)
- Charter: charter.md (capability: `migrate-orchestrate` skill)
- Source files: `engine/phase_ready.py` (full), `engine/phase_blocked.py` (signatures), `engine/dependency_graph.py` (signatures)
- Sample: `skills/migrate-bootstrap/bootstrap.py` (helper pattern)
- Heuristics: 0 entries for module `migration-skills`

### Task 2 Context
- Spec: migrate-orchestrate.spec.md (Acceptance 5, 6; Error: STAMP_MISSING, DRIVER_NOT_FOUND)
- Source files: `engine/next_action.py` (full — status/driver_kind/macro_next/EXIT_UNRESOLVED), `engine/probe_phase.py` + `engine/get_phase.py` + `engine/stamp.py` (signatures)
- Constitution: Principle 1 (delegation-only, hard-stop on unresolved), Principle 2 (record-by-re-read)

### Task 3 Context
- Spec: migrate-orchestrate.spec.md (Acceptance 3, 7; Behaviors cli/skill/specialist dispatch)
- Source files: `engine/path_safety.py` (full), `engine/next_action.py` (driver_kind)
- Constitution: Principle 3 (backend/tooling-agnostic), Principle 4 (credentials by name), Principle 5 (no AI attribution)

### Task 4 Context
- Spec: migrate-orchestrate.spec.md (Acceptance 4; macro Behaviors; Error: pipeline sub-step fails)
- Source files: `engine/next_action.py` (`compute_macro_next`, macro chain), driver_kind=`pipeline`

### Task 5 Context
- Spec: migrate-orchestrate.spec.md (Acceptance 8, 9, 10; loop-control Behaviors)
- Source files: `engine/project_status.py` (signatures), `engine/dependency_graph.py` (signatures), `engine/phase_ready.py`
- Constitution: Principle 6 (fail visibly — blocked report, no infinite loop)

### Task 6 Context
- Spec: migrate-orchestrate.spec.md (Invocation Modes; Idempotency; --dry-run; full Behaviors + Error table)
- Reference: `skills/migrate-bootstrap/SKILL.md` (frontmatter, announce, modes, idempotency, --dry-run, JSON-summary, error-table shape)
- Constitution: all six Non-Negotiable Principles + Skills coding standard (announce-at-start, invocation modes, Idempotency + --dry-run sections)

### Task 7 Context
- Spec: migrate-orchestrate.spec.md (Acceptance 11 — fixture-target; Preconditions)
- Charter: charter.md (Quality Attributes → Fixture-target verification, non-negotiable)
- Source files: `fixtures/adev-migrations-eval/`, all engine CLIs, `orchestrate.py` (from Tasks 1-5)

## Parallelization

- Group A (sequential): Task 1 → Task 2 → Task 3 → Task 4 → Task 5 — all build incrementally in `orchestrate.py` (shared file).
- Group B (sequential, depends on A): Task 6 (SKILL.md prose) references the helper surfaces finalized by A.
- Group C (sequential, depends on A+B): Task 7 (fixture-target acceptance) exercises the full helper + skill end-to-end.

All tasks touch the shared `orchestrate.py` or depend on it, so the plan is effectively sequential; no cross-group concurrency.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Frontier read + dispatch-set computation | small | unit | — | 2 create, 0 modify |
| 2 | next_action resolution, probe-before-dispatch, record-by-re-read | medium | unit | Task 1 | 1 create, 1 modify |
| 3 | Driver-kind dispatch + prompt sanitization & path safety | large | unit | Task 2 | 1 create, 1 modify |
| 4 | Pipeline macro-expansion (one sub-step/turn, resumable) | large | unit | Task 3 | 1 create, 1 modify |
| 5 | Backend projection, parallel scheduling, loop-control, dry-run/until | medium | unit | Task 4 | 1 create, 1 modify |
| 6 | Author migrate-orchestrate SKILL.md (delegation-only prose) | medium | unit | Task 5 | 1 create, 1 modify |
| 7 | Fixture-target acceptance (adev-migrations-eval) | large | unit | Task 6 | 1 create, 0 modify |

---

## Task Structure

### Task 1: Frontier read + dispatch-set computation [specialist: none]

**Charter capability:** `migrate-orchestrate` skill
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/skills/migrate-orchestrate/__init__.py`
- Create: `extensions/data-migration/skills/migrate-orchestrate/orchestrate.py`
- Test: `extensions/data-migration/skills/migrate-orchestrate/tests/test_frontier.py`

**Tests:** `extensions/data-migration/skills/migrate-orchestrate/tests/test_frontier.py`

**Context to load:** `engine/phase_ready.py`, `engine/dependency_graph.py`, `skills/migrate-bootstrap/bootstrap.py` (helper pattern).

- [ ] **Write failing test** — `compute_dispatch_set(frontier, blocked, in_flight, max_parallel, dependency_graph)` returns the dispatchable `(entity, phase)` tuples for a given fresh `phase_ready` frontier: excludes blocked tuples, excludes tuples whose graph-upstream is unsatisfied, and caps the returned set at `max_parallel`. Empty frontier → empty set. Assert the frontier input is treated as the single source of truth (no cached carry-over).
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/skills/migrate-orchestrate/tests/test_frontier.py` → FAIL (`orchestrate` module / `compute_dispatch_set` not defined).
- [ ] **Implement** — Create `__init__.py` and `orchestrate.py` with `compute_dispatch_set(...)` as a pure function over already-fetched CLI outputs (the prose calls `phase_ready`/`phase_blocked`/`dependency_graph` and passes their parsed JSON in). No I/O in the helper.
- [ ] **Verify test passes** — Run the same pytest command → PASS.
- [ ] **Commit** — Branch: `feat/migration-skills/orchestrate-helper`
  ```bash
  git add extensions/data-migration/skills/migrate-orchestrate/__init__.py extensions/data-migration/skills/migrate-orchestrate/orchestrate.py extensions/data-migration/skills/migrate-orchestrate/tests/test_frontier.py extensions/data-migration/skills/migrate-orchestrate/tests/__init__.py
  git commit -m "feat(migration-skills): frontier dispatch-set computation for orchestrate"
  ```

### Task 2: next_action resolution, probe-before-dispatch, record-by-re-read [specialist: none]

**Charter capability:** `migrate-orchestrate` skill
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Modify: `extensions/data-migration/skills/migrate-orchestrate/orchestrate.py`
- Test: `extensions/data-migration/skills/migrate-orchestrate/tests/test_record_reread.py`

**Tests:** `extensions/data-migration/skills/migrate-orchestrate/tests/test_record_reread.py`

**Context to load:** `engine/next_action.py` (status/driver_kind/macro_next, `EXIT_UNRESOLVED = 3`), `engine/probe_phase.py`, `engine/get_phase.py`, `engine/stamp.py`; Constitution Principles 1 & 2.

- [ ] **Write failing test** — (a) `should_skip_for_probe(probe_result)` → True when the phase probe already holds (probe-before-dispatch stamps + skips). (b) `reconcile_after_dispatch(pre_phase, post_phase, claim)` re-reads `get_phase`/`probe_phase`: when state advanced → `recorded`; when subagent claimed `done` but state did NOT advance → `stamp_missing` (signalling re-dispatch-once-then-block). (c) `classify_next_action(result)` maps engine `status: unresolved` → `DRIVER_NOT_FOUND` hard-stop sentinel (never a fabricated fallback driver).
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/skills/migrate-orchestrate/tests/test_record_reread.py` → FAIL (functions undefined).
- [ ] **Implement** — Add `should_skip_for_probe`, `reconcile_after_dispatch` (with a `STAMP_MISSING` state + a `redispatch_count` guard so a second failed reconcile yields `blocked`), and `classify_next_action` to `orchestrate.py`. Never synthesize a driver on `unresolved`.
- [ ] **Verify test passes** — same command → PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/skills/migrate-orchestrate/orchestrate.py extensions/data-migration/skills/migrate-orchestrate/tests/test_record_reread.py
  git commit -m "feat(migration-skills): probe-before-dispatch and record-by-re-read reconciliation"
  ```

### Task 3: Driver-kind dispatch + prompt sanitization & path safety [specialist: none]

**Charter capability:** Driver-kind dispatch policy
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Modify: `extensions/data-migration/skills/migrate-orchestrate/orchestrate.py`
- Test: `extensions/data-migration/skills/migrate-orchestrate/tests/test_dispatch.py`

**Tests:** `extensions/data-migration/skills/migrate-orchestrate/tests/test_dispatch.py`

**Context to load:** `engine/path_safety.py` (project-root descendant validation), `engine/next_action.py` (driver_kind); Constitution Principles 3, 4, 5.

- [ ] **Write failing test** — (a) `plan_dispatch(unit)` routes by `driver_kind`: `cli` → run-directly descriptor; `skill`/`specialist` → fresh-subagent descriptor naming the skill/role; `pipeline` → macro descriptor. (b) `sanitize_for_prompt(entity_id, phase, driver_path)` escapes/neutralizes entity-derived strings so no raw source-derived value is interpolated verbatim (prompt-injection guard) — a crafted entity name with newlines/backticks/`{{ }}` is neutralized. (c) `validate_dispatch_path(project_root, path)` rejects `..`, absolute escapes, and unresolved symlinks with a `PATH_ESCAPE` sentinel (reuse `path_safety`). (d) Assert no credential literal is ever embedded — only env-var names pass through.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/skills/migrate-orchestrate/tests/test_dispatch.py` → FAIL.
- [ ] **Implement** — Add `plan_dispatch`, `sanitize_for_prompt`, and `validate_dispatch_path` (delegating to `engine/path_safety.py`) to `orchestrate.py`. The helper produces dispatch *descriptors*; actual subagent invocation is the SKILL.md prose's job (delegation purity).
- [ ] **Verify test passes** — same command → PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/skills/migrate-orchestrate/orchestrate.py extensions/data-migration/skills/migrate-orchestrate/tests/test_dispatch.py
  git commit -m "feat(migration-skills): driver-kind dispatch routing with prompt sanitization and path safety"
  ```

### Task 4: Pipeline macro-expansion (one sub-step per turn, resumable) [specialist: none]

**Charter capability:** `pipeline` macro dispatch
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 3
**Files:**
- Modify: `extensions/data-migration/skills/migrate-orchestrate/orchestrate.py`
- Test: `extensions/data-migration/skills/migrate-orchestrate/tests/test_macro.py`

**Tests:** `extensions/data-migration/skills/migrate-orchestrate/tests/test_macro.py`

**Context to load:** `engine/next_action.py` (`compute_macro_next`, the fixed adev macro chain `/adev:specify → /adev:review-specs → /adev:plan → /adev:route → /adev:implement → /adev:validate`).

- [ ] **Write failing test** — (a) `next_macro_substep(recorded_substeps, available_steps)` returns the single next adev step named by `macro_next` (one sub-step/turn), skipping `route` when absent. (b) Resumability: given a partial `recorded_substeps`, it resumes at `macro_next` and never re-emits a completed step. (c) When `macro_next` is `null` AND the phase probe holds → returns a `stamp_phase` decision; when a sub-step is reported failed → returns `blocked_at(step)` (re-entered at `macro_next`).
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/skills/migrate-orchestrate/tests/test_macro.py` → FAIL.
- [ ] **Implement** — Add `next_macro_substep` and the macro decision logic to `orchestrate.py`, consuming the engine's `macro_next` (do not re-derive the chain — defer to `next_action`'s output). Record `<phase>/<step>` sub-events by re-reading the adev step's own lifecycle completion (helper exposes the decision; prose reads lifecycle).
- [ ] **Verify test passes** — same command → PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/skills/migrate-orchestrate/orchestrate.py extensions/data-migration/skills/migrate-orchestrate/tests/test_macro.py
  git commit -m "feat(migration-skills): resumable pipeline macro sub-step expansion"
  ```

### Task 5: Backend projection, parallel scheduling, loop-control, dry-run/until [specialist: none]

**Charter capability:** Parallel dispatch by dependency graph; Idempotency + resume/until/dry-run modes
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 4
**Files:**
- Modify: `extensions/data-migration/skills/migrate-orchestrate/orchestrate.py`
- Test: `extensions/data-migration/skills/migrate-orchestrate/tests/test_loop.py`

**Tests:** `extensions/data-migration/skills/migrate-orchestrate/tests/test_loop.py`

**Context to load:** `engine/project_status.py` (`StatusSink`), `engine/dependency_graph.py`, `engine/phase_ready.py`; Constitution Principle 6.

- [ ] **Write failing test** — (a) `should_continue(progressed_count, frontier_nonempty)` → True only while progress is made AND frontier non-empty; (b) `loop_stop_report(remaining_blocked)` → the blocked report when zero entities advanced and all remaining are blocked (no infinite resume); (c) `cap_parallel(dispatch_set, max_parallel)` honours `--max-parallel` (default `min(8, cores-2)`) gated by the dependency graph; (d) `dry_run_plan(frontier, resolved_drivers)` returns the frontier + the driver each tuple would dispatch and marks `dispatched: 0`; (e) `apply_until(dispatch_set, until_phase)` stops each entity at the target phase; (f) `summary(...)` shapes the structured JSON summary (advanced, skipped, blocked, dispatched, dry_run).
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/skills/migrate-orchestrate/tests/test_loop.py` → FAIL.
- [ ] **Implement** — Add `should_continue`, `loop_stop_report`, `cap_parallel`, `dry_run_plan`, `apply_until`, and `summary` to `orchestrate.py`. Backend projection is a descriptor (`project_status` call list) the prose executes each turn; the helper shapes what to project.
- [ ] **Verify test passes** — same command → PASS. Then run the full helper suite: `pytest -q extensions/data-migration/skills/migrate-orchestrate/tests/` → PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/skills/migrate-orchestrate/orchestrate.py extensions/data-migration/skills/migrate-orchestrate/tests/test_loop.py
  git commit -m "feat(migration-skills): parallel scheduling, loop-control, dry-run and until modes"
  ```

### Task 6: Author migrate-orchestrate SKILL.md (delegation-only prose) [specialist: none]

**Charter capability:** `migrate-orchestrate` skill; delegation protocol; bootstrap→orchestrate handoff
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 5
**Files:**
- Create: `extensions/data-migration/skills/migrate-orchestrate/SKILL.md`
- Modify: `extensions/data-migration/skills/migrate-bootstrap/SKILL.md:11-12` (verify the cross-link to the now-existing orchestrate skill resolves)
- Test: `extensions/data-migration/skills/migrate-orchestrate/tests/test_skill_md.py`

**Tests:** `extensions/data-migration/skills/migrate-orchestrate/tests/test_skill_md.py` — a structural lint test (parse the SKILL.md and assert the required sections exist; no prose behaviour executed here).

**Context to load:** `skills/migrate-bootstrap/SKILL.md` (canonical shape); all six Constitution Non-Negotiable Principles; Skills coding standard.

- [ ] **Write failing test** — Parse `SKILL.md` and assert: YAML frontmatter has `name: migrate-orchestrate` + a non-empty `description`; an announce-at-start line is present; an Invocation Modes block lists `--charter`, `--entity`, `--resume`, `--until`, `--max-parallel`, `--dry-run`; an Idempotency section and a `--dry-run` section both exist; a delegation-only contract statement is present; an error table names `DRIVER_NOT_FOUND`, `STAMP_MISSING`, `PATH_ESCAPE`.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/skills/migrate-orchestrate/tests/test_skill_md.py` → FAIL (file/sections missing).
- [ ] **Implement** — Author `SKILL.md` mirroring `migrate-bootstrap`'s structure: frontmatter, announce line, Delegation-Only Contract (coordinator-only; dispatch the engine-resolved driver, never do a phase's work; on `unresolved` hard-stop `DRIVER_NOT_FOUND`, exit 3), the per-turn loop (read `phase_ready`/`phase_blocked` fresh → `next_action` → probe-before-dispatch → dispatch by `driver_kind` → record by re-reading `get_phase`/`probe_phase` → project via `StatusSink` → re-invoke `--resume`), the pipeline macro-expansion description (one sub-step/turn, resumable, route-skipped-when-absent), Invocation Modes, Idempotency, --dry-run, credentials-by-name + path-safety + prompt-sanitization note, no-AI-attribution note, the structured JSON summary, the bootstrap→orchestrate handoff (disk+backend only), and the error table. Reference `orchestrate.py` as the deterministic helper. Verify/repair the bootstrap cross-link.
- [ ] **Verify test passes** — same command → PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/skills/migrate-orchestrate/SKILL.md extensions/data-migration/skills/migrate-orchestrate/tests/test_skill_md.py extensions/data-migration/skills/migrate-bootstrap/SKILL.md
  git commit -m "feat(migration-skills): author migrate-orchestrate SKILL.md"
  ```

### Task 7: Fixture-target acceptance (adev-migrations-eval) [specialist: none]

**Charter capability:** `migrate-orchestrate` skill (charter-mandated fixture-target verification)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 6
**Files:**
- Create: `extensions/data-migration/skills/migrate-orchestrate/tests/test_fixture_target.py`

**Tests:** `extensions/data-migration/skills/migrate-orchestrate/tests/test_fixture_target.py`

**Context to load:** `fixtures/adev-migrations-eval/`, all engine CLIs, the finished `orchestrate.py`; charter Quality Attributes → Fixture-target verification (non-negotiable); spec Acceptance 11 + Preconditions.

- [ ] **Write failing test** — Against the bootstrapped `adev-migrations-eval` charter (entities + `stg_*→order_summary` edges seeded via the backend; bootstrap as the test fixture/precondition): drive the orchestration decision path so at least one entity advances one phase via a **dispatched `cli` driver**; assert the advance is recorded by **re-reading state** (`get_phase`/`probe_phase`, not a claim) and projected to the backend (`StatusSink`). Then assert a re-run on the fully-advanced entity dispatches **zero** subagents/drivers (idempotent). If `phase_ready` is empty for a charter that should have entities, assert the orchestrator stops and directs to `/migrate-bootstrap`.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/skills/migrate-orchestrate/tests/test_fixture_target.py` → FAIL (or RED on the not-yet-wired end-to-end path).
- [ ] **Implement** — Wire the fixture test using the real engine CLIs + `orchestrate.py` helper against `fixtures/adev-migrations-eval` (use the `fake`/adev-native backend per the engine test conventions). Seed via `migrate-bootstrap` in the fixture setup. Ensure the advance + idempotent re-run + empty-frontier-stop assertions all hold.
- [ ] **Verify test passes** — same command → PASS. Then run the entire suite: `pytest -q` (repo root) → PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/skills/migrate-orchestrate/tests/test_fixture_target.py
  git commit -m "test(migration-skills): fixture-target acceptance advancing an adev-migrations-eval entity"
  ```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q`
- Lint passes: `ruff check .`
- All acceptance criteria from the spec satisfied — including the non-negotiable charter-level fixture-target check (Task 7).
