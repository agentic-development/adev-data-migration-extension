<!-- partial_schema: plan@1 -->

# Implementation Plan: Driver Resolution — next_action

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-engine/charter.md
> **Spec:** .context-index/specs/features/migration-engine/driver-resolution.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-03)
> **Platform:** adev extension (Claude Code plugin), Python 3.11+ (stdlib-first + PyYAML via the contract loader), pytest

**Goal:** Build `next_action`, the read-only per-entity resolver that returns the entity's next phase and the named driver bound to `(entity_type, next_phase)` as a tagged-union result, hard-stopping (exit 3) when no driver is bound.

**Architecture:** `next_action` composes three already-shipped engine modules — `get_phase` (current phase from the per-entity JSONL), `phase_contract.load_contract` + `skill_by_phase` (the `SKILL_BY_PHASE` projection), and the positional token-substitution + `shell=False` contract established by `probe_phase`. It is a pure function of (contract + lifecycle log): it computes the successor phase from the contract's ordered enum, resolves the driver, projects the loader's `{name, kind, command}` to output `{driver, driver_kind, command}`, substitutes `{entity}`/`{slug}`/`{entity_type}` positionally into the argv, and for a `pipeline`-kind driver additionally reads per-phase macro sub-events to compute `macro_next`. No writes, no network, no private state — two calls with no intervening `stamp` return byte-identical output.

---

## File Structure

**Create:**
- `extensions/data-migration/engine/next_action.py` — the `next_action` CLI + resolver (successor computation, driver resolution, token substitution, macro_next, tagged-union emission)
- `extensions/data-migration/engine/tests/test_next_action.py` — unit tests (ready / terminal / unknown / unresolved; substitution + shell=False contract; idempotent byte-identical reads; macro_next)
- `extensions/data-migration/engine/tests/test_next_action_fixture_target.py` — charter-mandated fixture-target test over the `adev-migrations-eval` reference contract

**Modify:**
- `extensions/data-migration/engine/lifecycle_errors.py:25-37,44-46` — add the `INVALID_ENTITY_ID` named error code (exit 2) to the `__all__` export list and the constants block; reuse the existing canonical `UNKNOWN_ENTITY_TYPE` and `PATH_ESCAPE`

**Reference (read, do not modify):**
- `extensions/data-migration/engine/phase_contract.py:295-311` — `skill_by_phase()` projection returns the `{name, kind, command}` driver object `next_action` resolves and renames
- `extensions/data-migration/engine/get_phase.py:32-56` — current-phase read pattern (`P_UNKNOWN` sentinel, `last_transition`, slug split, JSON summary on stdout)
- `extensions/data-migration/engine/probe_phase.py:62-70,114-121` — `_substitute()` positional token substitution and the `shell=False` execution contract (SEC-DR-1) to mirror exactly
- `extensions/data-migration/engine/lifecycle_log.py:89-123` — `iter_events()` for reading per-phase macro sub-events fresh each call
- `extensions/data-migration/engine/lifecycle_errors.py:63-79` — `LifecycleError` (named code + explicit `exit_code`) pattern for the `unresolved` exit-3 stop and the validation exit-2 codes
- `extensions/data-migration/engine/tests/test_get_phase.py:1-40` — test harness pattern (`main(argv)`, `tmp_path`, `capsys`, `append_transition` seeding)
- `extensions/data-migration/contracts/migration-phases.yaml` — the fixture reference contract the fixture-target test loads

## Context Packets

### Task 1 Context (successor computation)
- Spec: `driver-resolution.spec.md` (Behaviors 1-3, criteria: terminal, P_UNKNOWN → first phase)
- Charter: `charter.md` (capability: `next_action` resolver; invariant: ordered transitions, never skips)
- Source files: `phase_contract.py` (full read — normalized `entity_types[].phases[].index`), `get_phase.py` (full read — `P_UNKNOWN` sentinel + `last_transition`)
- ADR: none
- Heuristics: none for module `migration-engine`

### Task 2 Context (driver resolution + unresolved)
- Spec: `driver-resolution.spec.md` (Behaviors 1 + 4; Error Cases: unbound tuple → exit 3, entity type absent → `UNKNOWN_ENTITY_TYPE`)
- Charter: `charter.md` (Principle 1: total driver resolution or `UNRESOLVED` hard-stop; exit-code space `3` = unresolved, distinct from `1`)
- Source files: `phase_contract.py:295-311` (`skill_by_phase` signatures), `lifecycle_errors.py` (full read — `UNKNOWN_ENTITY_TYPE`, `LifecycleError`, `bound_echo`)
- Constitution: Principle 1 (delegation-only, never invent a fallback), Principle 6 (fail visibly)

### Task 3 Context (token substitution + shell=False)
- Spec: `driver-resolution.spec.md` (SEC-DR-1 normative block, criteria: charset/length validation, positional substitution, `shell=False` mandate; Error Cases: `INVALID_ENTITY_ID`)
- Source files: `probe_phase.py:62-70` (`_substitute` to mirror), `phase_contract.py:67-68` (the `{slug}` / `{entity_type}` charset regexes to reuse verbatim)
- Constitution: Principle 4 (credentials by name only), SEC-1/SEC-DR-1

### Task 4 Context (macro_next for pipeline drivers)
- Spec: `driver-resolution.spec.md` (Behavior 7 — `pipeline` kind; the fixed macro chain `["specify","review-specs","plan","route","implement","validate"]`; per-phase `<next_phase>/<step>` sub-events; `null` when all done)
- Source files: `lifecycle_log.py:89-123` (`iter_events` to read sub-events fresh), `get_phase.py` (entity-filtered read pattern)
- Charter: `charter.md` (capability: Macro-phase `pipeline` resolution; resume point for `migrate-orchestrate`)

### Task 5 Context (next_action CLI + tagged-union emission)
- Spec: `driver-resolution.spec.md` (Result shape tagged-union block; all Acceptance Criteria; Postconditions; Error Cases full table; exit-code map 0/2/3)
- Source files: `get_phase.py` (full read — argparse parser, `main`/`run` split, exception-to-exit mapping), `probe_phase.py` (full read — multi-exception `main` handler, exit-code constants)
- Charter: `charter.md` (uniform engine-wide exit-code convention)

### Task 6 Context (unit tests)
- Spec: `driver-resolution.spec.md` (every Behavior + Acceptance Criterion)
- Source files: `tests/test_get_phase.py` (full read — harness), `tests/test_probe_phase.py` (substitution + shell=False assertions), `tests/test_phase_contract.py` (contract-fixture construction)

### Task 7 Context (fixture-target test)
- Spec: `driver-resolution.spec.md` (Acceptance: fixture-target over `transformation_pipeline:order_summary`)
- Charter: `charter.md` (Quality Attributes: Fixture-target verification — non-negotiable)
- Source files: `tests/test_reference_contract.py` (full read — `REPO_ROOT`/`EXT_ROOT`/`CONTRACT` resolution pattern), `contracts/migration-phases.yaml` (the reference entity types + phases + driver kinds)

## Parallelization

- Group A (sequential): Task 1 → Task 2 → Task 3 → Task 4 → Task 5 — all author/extend `next_action.py` (shared file)
- Group B (independent of A's internals, depends on Task 5's CLI surface): Task 6 (unit tests), Task 7 (fixture-target test)

Tasks 6 and 7 share no source file with each other and can run in parallel once Task 5 lands the CLI. The `lifecycle_errors.py` edit (Task 3) is the only cross-file modify and is sequenced inside Group A.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Successor phase computation | small | unit | — | 1 create, 1 modify (test) |
| 2 | Driver resolution + unresolved hard-stop | small | unit | Task 1 | 0 create, 2 modify |
| 3 | Token substitution + shell=False contract | small | unit | Task 2 | 1 modify (lifecycle_errors), 1 modify |
| 4 | macro_next for pipeline drivers | medium | unit | Task 2 | 0 create, 2 modify |
| 5 | next_action CLI + tagged-union emission | medium | unit | Task 1, 2, 3, 4 | 0 create, 1 modify |
| 6 | Unit tests (ready/terminal/unknown/unresolved + safety + idempotency) | medium | unit | Task 5 | 0 create, 1 modify |
| 7 | Fixture-target test (adev-migrations-eval) | medium | unit | Task 5 | 1 create |

---

## Tasks

> Tasks 1-5 build `next_action.py` incrementally as plain functions, then wire the CLI. Each task adds its function + a focused failing test first. To keep TDD honest while a single module grows, early tasks import the not-yet-written symbol (RED = `ImportError`/`AttributeError`), implement it, then go GREEN. Tests 6-7 are the broad behavioral + fixture-target suites.

### Task 1: Successor phase computation [specialist: none]

**Charter capability:** `next_action` resolver (ordered-transition invariant)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/next_action.py`
- Test: `extensions/data-migration/engine/tests/test_next_action.py`

**Tests:** `extensions/data-migration/engine/tests/test_next_action.py`

**Context to load:**
- `extensions/data-migration/engine/phase_contract.py` (normalized `entity_types[<t>]["phases"]` list — list order IS the enum, each phase has `index`)
- `extensions/data-migration/engine/get_phase.py` (`P_UNKNOWN` sentinel)

- [ ] **Write failing test** — for a contract whose `transformation_pipeline` enum is `[MODEL, GENERATE, BUILD, TEST]`: `next_phase("transformation_pipeline", "P_UNKNOWN")` → `MODEL` (first phase); `next_phase("transformation_pipeline", "MODEL")` → `GENERATE`; `next_phase("transformation_pipeline", "TEST")` → `None` (terminal). Build the contract with `load_contract` over a temp `migration-phases.yaml` (follow `test_phase_contract.py`).
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: FAIL — `cannot import name 'next_phase' from 'next_action'`.
- [ ] **Implement** — In `next_action.py`, add `P_UNKNOWN = "P_UNKNOWN"` and `next_phase(contract, entity_type, current_phase) -> str | None`: locate the entity type's ordered `phases`; for `P_UNKNOWN` return `phases[0]["name"]`; otherwise find the current phase's `index` and return `phases[index+1]["name"]`, or `None` when current is the last phase (terminal). Raise `LifecycleError(UNKNOWN_ENTITY_TYPE, bound_echo(entity_type))` when the type is absent (Behavior: entity type absent → exit 2). Phase-name format is NOT re-validated here (delegated to the loader, per Preconditions).
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: PASS.
- [ ] **Commit** — Branch (if not already created): `feat/migration-engine/next-action`
  ```bash
  git add extensions/data-migration/engine/next_action.py extensions/data-migration/engine/tests/test_next_action.py
  git commit -m "feat(migration-engine): add next_phase successor computation for next_action"
  ```

### Task 2: Driver resolution + unresolved hard-stop [specialist: none]
**Depends on:** Task 1

**Charter capability:** `next_action` resolver (total driver resolution or `UNRESOLVED` hard-stop — Principle 1)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/next_action.py`
- Test: `extensions/data-migration/engine/tests/test_next_action.py`

**Tests:** `extensions/data-migration/engine/tests/test_next_action.py`

**Context to load:**
- `extensions/data-migration/engine/phase_contract.py:295-311` (`skill_by_phase` returns `{name, kind, command}`)
- `extensions/data-migration/engine/lifecycle_errors.py` (`UNKNOWN_ENTITY_TYPE`, `LifecycleError`, `bound_echo`)

- [ ] **Write failing test** — `resolve_driver(contract, "transformation_pipeline", "GENERATE")` returns the `{name, kind, command}` for the bound driver; `resolve_driver` for an `(entity_type, phase)` with no `SKILL_BY_PHASE` binding returns `None` (the caller maps `None` → `unresolved`). Use a contract with a deliberately unbound successor (e.g. an entity type whose last real phase has a successor name absent from `SKILL_BY_PHASE`) — or assert the `None` path via a phase not present in the projection.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: FAIL — `cannot import name 'resolve_driver'`.
- [ ] **Implement** — Add `resolve_driver(contract, entity_type, phase) -> dict | None` projecting `skill_by_phase(contract)` once and returning `sbp.get((entity_type, phase))` (the `{name, kind, command}` object) or `None`. Do NOT fabricate a fallback driver (Principle 1). The `unresolved` → exit-3 mapping and tuple-naming happen in the CLI (Task 5); this function only reports presence/absence.
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/engine/next_action.py extensions/data-migration/engine/tests/test_next_action.py
  git commit -m "feat(migration-engine): resolve driver from SKILL_BY_PHASE, None when unbound"
  ```

### Task 3: Token substitution + shell=False contract [specialist: none]
**Depends on:** Task 2

**Charter capability:** `next_action` resolver (SEC-DR-1 — charset/length-validated positional substitution, shell=False mandate)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/lifecycle_errors.py:25-37,44-46` (add `INVALID_ENTITY_ID`)
- Modify: `extensions/data-migration/engine/next_action.py`
- Test: `extensions/data-migration/engine/tests/test_next_action.py`

**Tests:** `extensions/data-migration/engine/tests/test_next_action.py`

**Context to load:**
- `extensions/data-migration/engine/probe_phase.py:62-70` (`_substitute` — mirror its positional `token.replace("{"+key+"}", value)` exactly)
- `extensions/data-migration/engine/phase_contract.py:67-68` (`PHASE_NAME_RE` neighbourhood — reuse `ENTITY_TYPE_NAME_RE = ^[a-z][a-z0-9_]*$`; define `SLUG_RE = ^[a-z0-9_\-]+$`, ≤128)

- [ ] **Write failing test** — (a) `validate_entity_parts("transformation_pipeline", "order_summary")` passes; a `{slug}` with a `/` or `;` or >128 chars raises `LifecycleError` rendering `INVALID_ENTITY_ID:<bounded id>` exit 2 BEFORE any substitution; an `entity_type` violating `^[a-z][a-z0-9_]*$` raises `UNKNOWN_ENTITY_TYPE` (canonical shared code). (b) `substitute_command(["migrate","model","{entity}","{slug}"], entity, slug, entity_type)` returns a list with all tokens resolved and NO `{...}` remaining, never string-joined.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: FAIL — `INVALID_ENTITY_ID` / `validate_entity_parts` undefined.
- [ ] **Implement** —
  1. In `lifecycle_errors.py`: add `INVALID_ENTITY_ID = "INVALID_ENTITY_ID"` to the constants block and to `__all__`.
  2. In `next_action.py`: add `SLUG_RE = re.compile(r"^[a-z0-9_\-]+$")` and reuse the entity-type charset. `validate_entity_parts(entity_type, slug)` — bound the echoed id to 128 chars via `bound_echo`; raise `INVALID_ENTITY_ID` (exit 2) on a bad/oversized slug, `UNKNOWN_ENTITY_TYPE` on a malformed entity_type; validate length (`len(slug) > 128`) before charset. `substitute_command(command, entity, slug, entity_type)` mirrors `probe_phase._substitute` (positional `.replace` per argv element); `entity = f"{entity_type}:{slug}"` composed from the two validated parts. Add a module docstring line stating the returned `command` MUST be executed `shell=False` (same obligation as `probe_phase`).
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/engine/lifecycle_errors.py extensions/data-migration/engine/next_action.py extensions/data-migration/engine/tests/test_next_action.py
  git commit -m "feat(migration-engine): charset-validated positional token substitution (SEC-DR-1)"
  ```

### Task 4: macro_next for pipeline drivers [specialist: none]
**Depends on:** Task 2

**Charter capability:** Macro-phase (`pipeline`) resolution — resumable macro expansion for `migrate-orchestrate`
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/next_action.py`
- Test: `extensions/data-migration/engine/tests/test_next_action.py`

**Tests:** `extensions/data-migration/engine/tests/test_next_action.py`

**Context to load:**
- `extensions/data-migration/engine/lifecycle_log.py:89-123` (`iter_events` — read per-phase macro sub-events fresh, entity-filtered)
- `extensions/data-migration/engine/get_phase.py:32-42` (slug → `<slug>.jsonl` log path)

- [ ] **Write failing test** — define `MACRO_CHAIN = ["specify","review-specs","plan","route","implement","validate"]`. Seed a log with macro sub-events for `<next_phase>/specify` and `<next_phase>/review-specs` done; `compute_macro_next(project_root, log_dir, entity, next_phase)` returns `"plan"` (first un-done step). With all six sub-events present → `None`. With none present → `"specify"`.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: FAIL — `compute_macro_next` undefined.
- [ ] **Implement** — Add `MACRO_CHAIN` and `compute_macro_next(project_root, log_dir, entity, next_phase) -> str | None`: read the entity's events fresh via `iter_events`, collect the set of macro sub-steps recorded for `next_phase` (a sub-event identified by a `<next_phase>/<step>` marker — match the lifecycle-log convention used by the macro sub-events: an event whose recorded phase/marker equals `f"{next_phase}/{step}"`), then return the first `step` in `MACRO_CHAIN` with no recorded sub-event, or `None` when all are present. Read-only, fresh every call (resume-correct after an interrupted macro). Do NOT dispatch the sub-step.
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/engine/next_action.py extensions/data-migration/engine/tests/test_next_action.py
  git commit -m "feat(migration-engine): compute macro_next resume point for pipeline drivers"
  ```

### Task 5: next_action CLI + tagged-union emission [specialist: none]
**Depends on:** Task 1, Task 2, Task 3, Task 4

**Charter capability:** `next_action` resolver (tagged-union result; uniform engine exit-code convention 0/2/3)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/next_action.py`
- Test: `extensions/data-migration/engine/tests/test_next_action.py`

**Tests:** `extensions/data-migration/engine/tests/test_next_action.py`

**Context to load:**
- `extensions/data-migration/engine/get_phase.py:59-80` (argparse parser, `main`/`run` split, exception→exit mapping)
- `extensions/data-migration/engine/probe_phase.py:141-168` (multi-exception `main` handler over `LifecycleError`/`PathEscape`/`ContractError`; named exit-code constants)

- [ ] **Write failing test** — `next_action.main([...])` for a ready entity prints `{"status":"ready","entity":...,"current_phase":...,"next_phase":...,"driver":<name>,"driver_kind":<kind>,"command":[...]}` and exits 0; a terminal entity prints `{"status":"terminal", ..., "next_phase":null}` exit 0; an unbound successor prints `{"status":"unresolved", ..., "next_phase":<P'>}` exit 3 (and names the tuple on stderr); a `pipeline`-kind ready result additionally carries `macro_next`. Assert `driver`/`driver_kind` are the renamed loader `{name, kind}` and that exit 3 is distinct from 0/2.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: FAIL — `main`/`run` not defined.
- [ ] **Implement** — Add exit-code constants (`EXIT_OK = 0`, `EXIT_UNRESOLVED = 3`; errors use `LifecycleError.exit_code = 2`). `run(args)`: split `--entity` into `entity_type`/`slug`; `validate_entity_parts`; `load_contract`; read current phase via `get_phase`'s `last_transition`/`P_UNKNOWN` (reuse, do not duplicate); `np = next_phase(...)`. If `np is None` → emit `terminal`, return 0. `driver = resolve_driver(contract, entity_type, np)`; if `None` → emit `unresolved` (echo the `(entity_type, np)` tuple to stderr), return 3. Else build `ready`: rename `{name→driver, kind→driver_kind}`, `command = substitute_command(driver["command"], ...)`; when `driver_kind == "pipeline"` add `macro_next = compute_macro_next(...)`. Emit the tagged-union JSON, return 0. `main(argv)` wraps `run` catching `(LifecycleError, PathEscape, ContractError)` → print `str(exc)` to stderr, return `exc.exit_code`. Add the argparse parser (`--project-root`, `--log-dir`, `--contract`, `--entity`) and the `if __name__ == "__main__"` guard. No `--dry-run` is needed (read-only command, writes nothing — note this in the docstring per the CLI convention).
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/engine/next_action.py extensions/data-migration/engine/tests/test_next_action.py
  git commit -m "feat(migration-engine): next_action CLI emits tagged-union result with 0/2/3 exits"
  ```

### Task 6: Unit tests — behaviors, safety, idempotency [specialist: none]
**Depends on:** Task 5

**Charter capability:** `next_action` resolver (full behavioral coverage; Testability quality attribute)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/tests/test_next_action.py`

**Tests:** `extensions/data-migration/engine/tests/test_next_action.py`

**Context to load:**
- `extensions/data-migration/engine/tests/test_get_phase.py` (harness: `main(argv)`, `tmp_path`, `capsys`, `append_transition` seeding)
- `extensions/data-migration/engine/tests/test_probe_phase.py` (shell=False / substitution assertions)

- [ ] **Write failing test** — round out coverage not pinned by Tasks 1-5: (a) every variant carries `entity` and a `status ∈ {ready,terminal,unresolved}`; (b) `P_UNKNOWN` entity → `next_phase` = first enum phase in the emitted `ready`; (c) `INVALID_ENTITY_ID` for a metacharacter `{slug}` exits 2 with a ≤128-char bounded echo and emits NO result JSON; (d) no `{...}` placeholder remains in any emitted `ready.command`; (e) **idempotency**: two `main` invocations with no intervening `stamp` produce byte-identical stdout (capture both, assert equal). Add the `shell=False` documentation assertion (the emitted result is a list, never a joined string).
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: FAIL on the newly-added cases.
- [ ] **Implement** — these are assertions over already-built behavior; if any fails, fix `next_action.py` minimally (no scope expansion). The idempotency case is the load-bearing regression guard for "reads are fresh, no persisted state."
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action.py`. Expected: PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/engine/tests/test_next_action.py extensions/data-migration/engine/next_action.py
  git commit -m "test(migration-engine): cover next_action variants, safety, and idempotent reads"
  ```

### Task 7: Fixture-target test (adev-migrations-eval) [specialist: none]
**Depends on:** Task 5

**Charter capability:** Fixture-target verification (charter non-negotiable, inherited by every spec)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/tests/test_next_action_fixture_target.py`

**Tests:** `extensions/data-migration/engine/tests/test_next_action_fixture_target.py`

**Context to load:**
- `extensions/data-migration/engine/tests/test_reference_contract.py` (full read — `REPO_ROOT`/`EXT_ROOT`/`CONTRACT` path resolution to reuse)
- `extensions/data-migration/contracts/migration-phases.yaml` (the reference `transformation_pipeline` enum `[MODEL, GENERATE, BUILD, TEST]` and its driver bindings/kinds)

- [ ] **Write failing test** — load the reference `contracts/migration-phases.yaml`; for fixture entity `transformation_pipeline:order_summary` at a known phase (e.g. seed a log stamping it to `MODEL`), assert `next_action` returns `status: ready`, `next_phase: GENERATE`, and the contract's expected `driver` (`generate_target`) + `driver_kind` (`skill`) with `{entity}`/`{slug}` substituted in `command` (no `{...}` remaining). Add a terminal case: entity stamped to `TEST` → `status: terminal`, `next_phase: null`, exit 0. Resolve paths with the `REPO_ROOT`/`EXT_ROOT` pattern from `test_reference_contract.py`.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action_fixture_target.py`. Expected: FAIL before `next_action` is wired, or on the binding assertion if run pre-Task-5.
- [ ] **Implement** — no production code if Tasks 1-5 are complete; this test exercises the shipped resolver against the real fixture contract. If the fixture-target assertion exposes a gap (e.g. driver rename, substitution), fix `next_action.py` minimally.
- [ ] **Verify test passes** — Run: `pytest -q extensions/data-migration/engine/tests/test_next_action_fixture_target.py`. Expected: PASS.
- [ ] **Commit**
  ```bash
  git add extensions/data-migration/engine/tests/test_next_action_fixture_target.py
  git commit -m "test(migration-engine): fixture-target next_action over adev-migrations-eval contract"
  ```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/engine/` so the stdlib-style imports resolve, matching the existing engine test suite)
- Lint passes: `ruff check .`
- Type check passes: not configured (stdlib-first engine; no separate type-check gate in the constitution)
- All acceptance criteria from `driver-resolution.spec.md` satisfied, including the charter-mandated fixture-target check over `adev-migrations-eval`

No `governance/gates.yaml` exists; the constitution Quality Gates above are authoritative.
