<!-- partial_schema: plan@1 -->

# Implementation Plan: Lifecycle Log and Phase Reads — stamp, get_phase, probe_phase

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-engine/charter.md
> **Spec:** .context-index/specs/features/migration-engine/lifecycle-log-and-phase-reads.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-03)
> **Platform:** Python 3.11+, stdlib-first, PyYAML (already declared), pytest

**Goal:** Build the append-only per-entity lifecycle log and the three operations over it — `stamp` (single writer of a phase transition), `get_phase` (entity-filtered current-phase read), and `probe_phase` (read-only source-of-truth probe runner) — so an entity's phase is answerable and advanceable purely from disk with no engine-private state.

**Architecture:** A new `lifecycle_log.py` library provides entity-filtered JSONL iteration, last-transition resolution, and atomic single-line append, reusing the existing `path_safety.safe_resolve`/`safe_open` guard and the `phase_contract` loader to validate entity-type/phase membership. Three thin CLI modules (`stamp.py`, `get_phase.py`, `probe_phase.py`) wrap the library and emit a structured JSON summary on stdout, following the engine-wide uniform exit-code convention (0 affirmative, 1 determinable-negative, 2 named fail-fast, 3 undeterminable). Named errors live in a new `lifecycle_errors.py` mirroring `phase_contract_errors.py`. Disk is the only truth: every read re-derives phase state from the log; `stamp` is the sole mutator.

**Review notes addressed:** Reuses the named-error-code + path-safety conventions and PyYAML (already a declared engine dependency) from the already-implemented `phase-contract-core` (`phase_contract.py`, `path_safety.py`, `phase_contract_errors.py`) and the `backends/` package, per the PASS_WITH_NOTES guidance.

---

## File Structure

All paths are relative to the repo root. Engine modules live flat in `extensions/data-migration/engine/` (no package `__init__.py`; pytest inserts the engine root on `sys.path`, mirroring `phase_contract.py`).

**Create:**
- `extensions/data-migration/engine/lifecycle_errors.py` — Named error codes + `LifecycleError(code, message, exit_code)` mirroring `phase_contract_errors.py` (bounded-echo reuse).
- `extensions/data-migration/engine/lifecycle_log.py` — Log reader/writer library: entity-filtered JSONL iteration, last-transition resolution (with `skipped[]`/`LOG_LAST_LINE_CORRUPT`), atomic single-line append, evidence bounding.
- `extensions/data-migration/engine/stamp.py` — `stamp` CLI: validate `(entity, from, to[, evidence][, blocker_reason])` against the contract, atomically append one `phase_transition` event, emit JSON summary.
- `extensions/data-migration/engine/get_phase.py` — `get_phase` CLI: entity-filtered last `to` or `P_UNKNOWN`; JSON summary with `skipped[]`.
- `extensions/data-migration/engine/probe_phase.py` — `probe_phase` CLI: run a phase's declared `probe` (`shell=False`, timeout), map `reached_when`, exit 0/1/2/3.
- `extensions/data-migration/engine/tests/test_lifecycle_log.py` — Library unit tests (append atomicity, entity-filter isolation, malformed-line `skipped[]`, last-line-corrupt escalation, evidence bounds).
- `extensions/data-migration/engine/tests/test_stamp.py` — `stamp` CLI tests (happy path, `UNKNOWN_PHASE`, `UNKNOWN_ENTITY_TYPE`, `EVIDENCE_TOO_LARGE`/`INVALID_EVIDENCE`, `LOG_APPEND_ERROR`, `PATH_ESCAPE`).
- `extensions/data-migration/engine/tests/test_get_phase.py` — `get_phase` CLI tests (last `to`, `P_UNKNOWN`, entity-filter isolation, `skipped[]` warning).
- `extensions/data-migration/engine/tests/test_probe_phase.py` — `probe_phase` CLI tests (reached exit 0, not-reached exit 1, `not-probeable` exit 3, `PROBE_EXEC_ERROR` exit 2, `stdout_json_true`).
- `extensions/data-migration/engine/tests/test_lifecycle_fixture_target.py` — **Fixture-target** stamp→get_phase→probe round-trip on a fixture entity against the reference `migration-phases.yaml` + a scratch lifecycle log.

**Reference (read, do not modify):**
- `extensions/data-migration/engine/path_safety.py` — Reuse `safe_resolve`/`safe_open` and the `PathEscape`/`PATH_ESCAPE` pattern for every log path.
- `extensions/data-migration/engine/phase_contract_errors.py` — Mirror `ContractError`/`bound_echo`/named-code structure for `lifecycle_errors.py`.
- `extensions/data-migration/engine/phase_contract.py` — Use `load_contract` + `skill_by_phase` to validate entity-type/phase membership in `stamp` and to locate a phase's `probe` in `probe_phase`.
- `extensions/data-migration/engine/tests/test_reference_contract.py` — Follow this fixture-target test's `REPO_ROOT`/`EXT_ROOT`/`CONTRACT` resolution pattern.
- `extensions/data-migration/contracts/migration-phases.yaml` — Reference contract; `transformation_pipeline` phases MODEL, GENERATE (no probe → exit-3 target), BUILD (`probe.kind: cli`, `reached_when: exit_zero`), TEST.

## Context Packets

### Task 1 Context (lifecycle_errors)
- Spec: `lifecycle-log-and-phase-reads.spec.md` (Error Cases table, exit-code criterion)
- Charter: `charter.md` (Invariant: "Uniform exit codes"; capability: `stamp`/`get_phase`/`probe_phase`)
- Source files (full read): `phase_contract_errors.py` — mirror `ContractError`, `bound_echo`, code constants.
- Constitution: Principle 4 (credentials by name only), Principle 6 (fail visibly).

### Task 2 Context (lifecycle_log library)
- Spec: `lifecycle-log-and-phase-reads.spec.md` (Log format normative section, `stamp`/`get_phase` behaviors, malformed-line behaviors)
- Source files (full read): `path_safety.py` (`safe_resolve`, `safe_open`); signatures of `phase_contract.py` (`load_contract`, `skill_by_phase`).
- Task 1 output: `lifecycle_errors.py` (named codes).
- Charter: Invariant "Tolerated faults are counted and surfaced" (`skipped[]`).

### Task 3 Context (stamp CLI)
- Spec: `stamp` behaviors + Error Cases (`UNKNOWN_PHASE`, `UNKNOWN_ENTITY_TYPE`, `EVIDENCE_TOO_LARGE`, `INVALID_EVIDENCE`, `LOG_APPEND_ERROR`).
- Source files: `lifecycle_log.py` (Task 2), `phase_contract.py` (`load_contract`).
- Sample CLI shape: none shipped; follow the JSON-summary-on-stdout convention from charter Quality Attributes (Observability).

### Task 4 Context (get_phase CLI)
- Spec: `get_phase` behaviors + entity-filter isolation criterion + `skipped[]` behavior.
- Source files: `lifecycle_log.py` (Task 2).

### Task 5 Context (probe_phase CLI)
- Spec: `probe_phase` behaviors (cli probe, `reached_when` mapping, `not-probeable` exit 3, `PROBE_EXEC_ERROR`, `--probe-timeout`); SEC-DR-1 (`shell=False`).
- Source files: `phase_contract.py` (`load_contract` to locate the phase `probe`), `lifecycle_errors.py`.
- Charter: exit-code convention (0/1/2/3).

### Task 6 Context (fixture-target round-trip)
- Spec: fixture-target acceptance criterion (`transformation_pipeline:order_summary`).
- Source files: `stamp.py`, `get_phase.py`, `probe_phase.py` (Tasks 3-5); `test_reference_contract.py` (path pattern).
- Reference: `contracts/migration-phases.yaml` (transformation_pipeline phases).

## Parallelization

- Group A (sequential): Task 1 → Task 2 (Task 2 imports Task 1's error codes).
- Group B (sequential, depends on A): Task 3 → Task 6, Task 4, Task 5 (all import `lifecycle_log` from Task 2; Task 6 imports all three CLIs).
- Tasks 3, 4, 5 are independent of each other (separate files) and can run in parallel once Group A is done; Task 6 runs last.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | `lifecycle_errors` named codes | small | unit | — | 1 create |
| 2 | `lifecycle_log` reader/writer library | medium | unit | Task 1 | 1 create, 1 test |
| 3 | `stamp` CLI | medium | unit | Task 2 | 1 create, 1 test |
| 4 | `get_phase` CLI | small | unit | Task 2 | 1 create, 1 test |
| 5 | `probe_phase` CLI | medium | unit | Task 2 | 1 create, 1 test |
| 6 | Fixture-target round-trip | medium | unit | Tasks 3,4,5 | 1 test |

All tasks resolve to the `unit` strategy (manifest declares no `test_strategies`; spec declares no `test_strategy` or `infra_requirements`). The fixture-target round-trip (Task 6) is an in-process pytest over a scratch log + the shipped reference contract — no external system, credential, or network — so no Test Infrastructure Requirements section is emitted.

## Task Structure

### Task 1: `lifecycle_errors` named codes [specialist: none]

**Charter capability:** `stamp` / `get_phase` / `probe_phase` (shared error substrate); Invariant "Uniform exit codes".
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/lifecycle_errors.py`
- Test: covered by Task 2-5 tests (error codes asserted at their call sites); a focused import smoke test is added in `tests/test_lifecycle_log.py`.

**Tests:** `extensions/data-migration/engine/tests/test_lifecycle_log.py` (asserts each code constant exists and `LifecycleError` renders `CODE:message`).

**Context to load:** `phase_contract_errors.py` (mirror structure).

- [ ] **Write failing test** — in `test_lifecycle_log.py`, assert `from lifecycle_errors import LifecycleError, UNKNOWN_PHASE, UNKNOWN_ENTITY_TYPE, EVIDENCE_TOO_LARGE, INVALID_EVIDENCE, LOG_APPEND_ERROR, LOG_LAST_LINE_CORRUPT, PROBE_EXEC_ERROR` and that `str(LifecycleError("X","y")) == "X:y"`.
- [ ] **Verify test fails** — `pytest -q extensions/data-migration/engine/tests/test_lifecycle_log.py` → `ModuleNotFoundError: lifecycle_errors`.
- [ ] **Implement** — `LifecycleError(Exception)` with `code`/`message`/`exit_code` (default 2), `__str__` → `f"{code}:{message}"`; reuse/re-export `bound_echo` from `phase_contract_errors`; declare named-code string constants: `UNKNOWN_PHASE`, `UNKNOWN_ENTITY_TYPE`, `EVIDENCE_TOO_LARGE`, `INVALID_EVIDENCE`, `LOG_APPEND_ERROR`, `LOG_LAST_LINE_CORRUPT`, `PROBE_EXEC_ERROR`. (`PATH_ESCAPE` is reused from `path_safety`/`phase_contract_errors`, not redefined.)
- [ ] **Verify test passes** — `pytest -q extensions/data-migration/engine/tests/test_lifecycle_log.py`.
- [ ] **Commit** — branch `feat/migration-engine/lifecycle-log`; `git commit -m "feat(migration-engine): add lifecycle error codes"`.

### Task 2: `lifecycle_log` reader/writer library [specialist: none]
**Depends on:** Task 1

**Charter capability:** "append-only lifecycle log format" + single-writer `stamp` substrate; Invariant "Tolerated faults are counted and surfaced".
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/lifecycle_log.py`
- Test: `extensions/data-migration/engine/tests/test_lifecycle_log.py`

**Tests:** `extensions/data-migration/engine/tests/test_lifecycle_log.py`.

**Context to load:** `path_safety.py` (`safe_resolve`, `safe_open`), `lifecycle_errors.py`, spec Log-format normative section.

- [ ] **Write failing test** — round-trip: `append_transition(root, log_path, entity, from_, to)` then `iter_events(...)`/`last_transition(...)` returns the stamped `to`; entity-filter isolation (two entities co-mingled in one file — a read for entity A never returns B's `to`); malformed historical line → `(events, skipped)` carries the offending line number and read still succeeds; a malformed line in the *resolved last* position → raises `LifecycleError(LOG_LAST_LINE_CORRUPT)`; oversized/non-printable evidence → raise `EVIDENCE_TOO_LARGE`/`INVALID_EVIDENCE`.
- [ ] **Verify test fails** — `pytest -q .../tests/test_lifecycle_log.py` → import/attribute error.
- [ ] **Implement** —
  - `iter_events(project_root, log_path, entity)`: `safe_resolve` the path (raises `PathEscape`), open via `safe_open`, parse each line with `json.loads`; collect a `skipped` list of `(line_no)` for malformed lines; filter to lines whose `entity` exactly equals the argument; return `(events, skipped)`.
  - `last_transition(...)`: walk filtered events; the resolved last line determines current phase. If the would-be last *physical* line for the entity is itself malformed, raise `LOG_LAST_LINE_CORRUPT` (do not silently fall back to a stale earlier line).
  - `validate_evidence(evidence)`: serialize to JSON; reject `> 4096` bytes (`EVIDENCE_TOO_LARGE`) or any non-printable/credential-shaped value (`INVALID_EVIDENCE`).
  - `append_transition(project_root, log_path, *, entity, from_, to, evidence=None, blocker_reason=None)`: build the event dict with ISO-8601 `ts` (`datetime.now(timezone.utc).isoformat()`), `event_type:"phase_transition"`; atomic single `O_APPEND` line write (`os.open(..., O_WRONLY|O_APPEND|O_CREAT)` + one `os.write` of `json.dumps(event)+"\n"`); on `OSError` raise `LOG_APPEND_ERROR` leaving the file byte-unchanged.
- [ ] **Verify test passes** — `pytest -q .../tests/test_lifecycle_log.py`.
- [ ] **Commit** — `git commit -m "feat(migration-engine): add lifecycle-log reader/writer library"`.

### Task 3: `stamp` CLI [specialist: none]
**Depends on:** Task 2

**Charter capability:** `stamp` writer (single writer; atomic append).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/stamp.py`
- Test: `extensions/data-migration/engine/tests/test_stamp.py`

**Tests:** `extensions/data-migration/engine/tests/test_stamp.py`.

**Context to load:** `lifecycle_log.py`, `phase_contract.py` (`load_contract`), `lifecycle_errors.py`.

- [ ] **Write failing test** — invoke `stamp.main([...])` (or `run(args)`): happy path appends exactly one line and exits 0 with a JSON summary; `to`/`from` not declared for the entity's type → `UNKNOWN_PHASE:<type>:<phase>` exit 2, nothing appended; entity type absent from contract → `UNKNOWN_ENTITY_TYPE:<type>` exit 2; evidence > 4 KiB → `EVIDENCE_TOO_LARGE` exit 2; non-printable evidence → `INVALID_EVIDENCE` exit 2; path escape → `PATH_ESCAPE` exit 2; append failure → `LOG_APPEND_ERROR` exit 2. Each failure writes nothing.
- [ ] **Verify test fails** — `pytest -q .../tests/test_stamp.py`.
- [ ] **Implement** — argparse CLI: `--project-root`, `--contract`, `--log-dir`, `--entity`, `--from`, `--to`, `--evidence` (JSON), `--blocker-reason`. Parse `entity` as `<entity_type>:<slug>`; `load_contract` then check `entity_type` ∈ contract (else `UNKNOWN_ENTITY_TYPE`) and `to`/`from` ∈ that type's phase names (else `UNKNOWN_PHASE`) — **no adjacency check** (ordering is the orchestrator's gate). Derive `log_path` from the slug under `--log-dir` (default `.context-index/lifecycle-state/`). Call `validate_evidence` then `append_transition`. On success print JSON `{ok, entity, from, to, log}` and exit 0. Catch `LifecycleError`/`PathEscape`/`ContractError`: print `CODE:message` to stderr, exit its `exit_code`.
- [ ] **Verify test passes** — `pytest -q .../tests/test_stamp.py`.
- [ ] **Commit** — `git commit -m "feat(migration-engine): add stamp CLI"`.

### Task 4: `get_phase` CLI [specialist: none]
**Depends on:** Task 2

**Charter capability:** `get_phase` reader (entity-filtered current phase).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/get_phase.py`
- Test: `extensions/data-migration/engine/tests/test_get_phase.py`

**Tests:** `extensions/data-migration/engine/tests/test_get_phase.py`.

**Context to load:** `lifecycle_log.py`.

- [ ] **Write failing test** — entity with events → JSON `{phase: <last to>}` exit 0; entity with no matching events → `{phase: "P_UNKNOWN"}` exit 0; entity-filter isolation (co-mingled file, never another entity's `to`); a malformed *historical* line → `skipped:[<line_no>]` present + stderr warning, still exit 0; malformed resolved-last line → `LOG_LAST_LINE_CORRUPT` exit 2; path escape → `PATH_ESCAPE` exit 2.
- [ ] **Verify test fails** — `pytest -q .../tests/test_get_phase.py`.
- [ ] **Implement** — argparse CLI: `--project-root`, `--log-dir`, `--entity`. Resolve `log_path` from slug; call `iter_events`/`last_transition`; print JSON `{entity, phase, skipped}` where `phase` is the resolved last `to` or `"P_UNKNOWN"`; if `skipped` non-empty, also emit a warning to stderr. Read-only (no writes). Map `LifecycleError`/`PathEscape` to `CODE:message` + their exit code.
- [ ] **Verify test passes** — `pytest -q .../tests/test_get_phase.py`.
- [ ] **Commit** — `git commit -m "feat(migration-engine): add get_phase CLI"`.

### Task 5: `probe_phase` CLI [specialist: none]
**Depends on:** Task 2

**Charter capability:** `probe_phase` runner (read-only source-of-truth probe).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/probe_phase.py`
- Test: `extensions/data-migration/engine/tests/test_probe_phase.py`

**Tests:** `extensions/data-migration/engine/tests/test_probe_phase.py`.

**Context to load:** `phase_contract.py` (`load_contract`), `lifecycle_errors.py`, SEC-DR-1 (`shell=False`).

- [ ] **Write failing test** — using a small contract fixture (or the reference contract) and stub `command` argv (e.g. `["true"]` / `["false"]` / a script emitting `true`): `reached_when: exit_zero` with child exit 0 → reached exit 0; child exit non-zero → not-reached exit 1; `reached_when: stdout_json_true` with stdout `true` → reached exit 0; phase with `probe.kind: none` or no `probe` → `not-probeable` JSON + **exit 3**; child error/timeout → `PROBE_EXEC_ERROR:<entity>:<phase>` exit 2; path escape on `--project-root`/`--contract` → `PATH_ESCAPE` exit 2. Assert no log writes occur.
- [ ] **Verify test fails** — `pytest -q .../tests/test_probe_phase.py`.
- [ ] **Implement** — argparse CLI: `--project-root`, `--contract`, `--entity`, `--phase`, `--probe-timeout` (default 30). `load_contract`; locate the phase's `probe` for the entity's type. If `probe` is absent or `kind == "none"` → print `{reached:null, status:"not-probeable"}` and exit 3. For `kind == "cli"`: positionally substitute `{entity}`/`{slug}`/`{entity_type}` into `probe.command`, run via `subprocess.run(..., shell=False, capture_output=True, timeout=...)`. Map `reached_when`: `exit_zero` → reached iff returncode 0; `stdout_json_true` → reached iff stdout parses to JSON `true` or `{"reached": true}`. reached → exit 0, not-reached → exit 1. On `TimeoutExpired`/`OSError`/non-zero-internal-error → `PROBE_EXEC_ERROR:<entity>:<phase>` exit 2. Never write the log (read-only). Print a JSON summary on stdout in all non-error cases.
- [ ] **Verify test passes** — `pytest -q .../tests/test_probe_phase.py`.
- [ ] **Commit** — `git commit -m "feat(migration-engine): add probe_phase CLI"`.

### Task 6: Fixture-target round-trip [specialist: none]
**Depends on:** Task 3, Task 4, Task 5

**Charter capability:** Fixture-target verification (charter non-negotiable, inherited by all specs).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Test: `extensions/data-migration/engine/tests/test_lifecycle_fixture_target.py`

**Tests:** `extensions/data-migration/engine/tests/test_lifecycle_fixture_target.py`.

**Context to load:** `test_reference_contract.py` (REPO_ROOT/EXT_ROOT/CONTRACT pattern), `contracts/migration-phases.yaml` (transformation_pipeline phases), `stamp.py`/`get_phase.py`/`probe_phase.py`.

- [ ] **Write failing test** — against the shipped reference `migration-phases.yaml` and a scratch `tmp_path` lifecycle dir, for fixture entity `transformation_pipeline:order_summary`:
  1. `get_phase` on the empty scratch log → `P_UNKNOWN`.
  2. `stamp` `from P_UNKNOWN to MODEL` (a declared phase) → exit 0, one line appended.
  3. `get_phase` → `MODEL`.
  4. `probe_phase` on `MODEL` (no probe in the reference contract) → `not-probeable` exit 3.
  5. `probe_phase` on `BUILD` (which has `probe.kind: cli`) with the command stubbed/substituted to a deterministic exit-0 binary → reached exit 0 (or assert not-reached exit 1 with an exit-1 stub) — verifying `reached_when: exit_zero` wiring end-to-end.
  6. Assert a `stamp` of an undeclared phase for `transformation_pipeline` → `UNKNOWN_PHASE` exit 2 and the scratch log is byte-unchanged.
- [ ] **Verify test fails** — `pytest -q .../tests/test_lifecycle_fixture_target.py` (before any wiring is complete / when run in isolation pre-implementation).
- [ ] **Implement** — no production code; assemble the round-trip by invoking the three CLIs' `main`/`run` entry points against the reference contract + scratch log. If `probe_phase` on `BUILD` requires a runnable command, point the substituted argv at a deterministic stub (e.g. `["true"]`) via a tmp contract copy, OR assert the not-reached path with `["false"]` — the goal is to exercise `reached_when` resolution over the real contract shape, not the fixture's project-specific probe binary.
- [ ] **Verify test passes** — `pytest -q .../tests/test_lifecycle_fixture_target.py`.
- [ ] **Commit** — `git commit -m "test(migration-engine): fixture-target lifecycle round-trip"`.

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/engine/`)
- Lint passes: `ruff check .`
- All acceptance criteria from the spec satisfied, including the fixture-target round-trip (Task 6) and the entity-filter isolation test.

No `governance/gates.yaml` present; constitution Quality Gates apply.

