<!-- partial_schema: plan@1 -->

# Implementation Plan: Backend Status Projection

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-engine/charter.md
> **Spec:** .context-index/specs/features/migration-engine/backend-status-projection.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-03)
> **Platform:** Python 3.11+ (stdlib-only engine core), pytest; adev extension (Claude Code plugin)

**Goal:** Build the engine's one-way, idempotent write path that projects each entity's current phase status (done / in-progress / blocked + enumerated reason) and the derived `depends_on` edge set onto the chosen task backend through the `task-backends` `StatusSink` interface.

**Architecture:** A new `dependency_graph`-style projection library (`backend_projection.py`) computes the desired backend state (per-entity `(phase, state, reason?)` and the `{from,to}` edge set) purely from the lifecycle log + contract via the existing `dependency_graph` and `probe_phase` reads, then diffs it against the backend's current `list_entities()` view and emits only the changed `upsert_status` / `set_blocked_reason` / `sync_edges` calls. A thin `project_status.py` CLI (argv + `--dry-run` + JSON summary) drives it, resolving the backend through `backends.factory.resolve_backend` so the engine never names a concrete backend (Principle 3). The library reuses `dependency_graph.compute_blocked`/`derive_edges`/`current_phase` and the `StatusSink` role contract; it is the projection counterpart of the read-side `EntitySource` frontier. All writes go through `StatusSink`, making this the single writer of backend status/edges (Principle "single writer per derived state").

---

## File Structure

**Create:**
- `extensions/data-migration/engine/backend_projection.py` — projection library: derive desired backend state, diff against current, emit minimal `StatusSink` mutations
- `extensions/data-migration/engine/project_status.py` — thin CLI driver (argv + `--dry-run` + JSON summary)
- `extensions/data-migration/engine/tests/test_backend_projection.py` — unit tests (status mapping, blocked reasons, edge convergence, idempotency, error surfacing) against a `FakeBackend` / fake `StatusSink`
- `extensions/data-migration/engine/tests/test_project_status_cli.py` — CLI tests (argv, `--dry-run`, JSON summary, exit codes)
- `extensions/data-migration/engine/tests/test_projection_fixture_target.py` — fixture-target test against the `adev-migrations-eval` entity set (charter non-negotiable)

**Modify:**
- (none expected — the `StatusSink` role, `BlockedReason`/`PhaseState` enums, and `BACKEND_PROJECTION_ERROR` / `STATUS_SINK_UNAVAILABLE` error codes already exist in `backends/`)

**Reference (read, do not modify):**
- `extensions/data-migration/engine/dependency_graph.py` — reuse `derive_edges`, `compute_blocked`, `current_phase`, `_classify_entity`, `phase_index`; the `{from,to}` edge shape is shared
- `extensions/data-migration/engine/backends/roles.py` — the `StatusSink` Protocol (`upsert_status` / `set_blocked_reason` / `sync_edges`) this plan consumes
- `extensions/data-migration/engine/backends/types.py` — `PhaseState`, `BlockedReason`, `DependencyEdge`, `EntityRecord`, `validate_entity_id` (128-char bound)
- `extensions/data-migration/engine/backends/fake.py` — the `FakeBackend` `call_log` test double + its convergence semantics
- `extensions/data-migration/engine/backends/errors.py` — `BACKEND_PROJECTION_ERROR`, `STATUS_SINK_UNAVAILABLE`, `BackendError` (exit 2)
- `extensions/data-migration/engine/phase_ready.py` / `phase_blocked.py` — follow this CLI shape (`run(args, *, source=None)`, `_build_parser`, `main`, error→stderr mapping)
- `extensions/data-migration/engine/probe_phase.py` — phase-reached probe used to decide `done` vs `in-progress`
- `extensions/data-migration/engine/tests/test_frontier_fixture_target.py` — the fixture-target staging→order_summary pattern to mirror

---

## Context Packets

### Task 1 Context (projection library — status + reason mapping)
- Spec: `backend-status-projection.spec.md` (Behavioral Contract; Acceptance Criteria 1-2; Behaviors 1-3)
- Charter: `charter.md` (capability: "Backend status projection"; invariant "single writer per derived state")
- Source files (full read): `dependency_graph.py`, `backends/roles.py`, `backends/types.py`, `backends/fake.py`
- Source files (signatures only): `phase_blocked.py`, `probe_phase.py` (`run`, `_build_parser`)
- Constitution: Principles 2 (idempotency / disk+backend truth), 3 (backend-agnostic), 6 (fail visibly)

### Task 2 Context (edge projection + convergence)
- Spec: `backend-status-projection.spec.md` (Acceptance Criteria 3-4; Behavior 4)
- Source files (full read): `dependency_graph.py` (`derive_edges`), `backends/types.py` (`DependencyEdge`), `backends/fake.py` (`sync_edges`, `edges()`)
- Note: `sync_edges` projects topology only (`{from,to}`); `required_upstream_phase` is intentionally dropped (gate stays engine-side)

### Task 3 Context (idempotency diff)
- Spec: `backend-status-projection.spec.md` (Acceptance Criterion 5; Behavior 5; Postconditions)
- Source files (full read): `backends/fake.py` (`list_entities`, `call_log`, `edges()`), the Task 1-2 outputs
- Charter: invariant "Probe-respecting idempotency"

### Task 4 Context (CLI driver)
- Spec: `backend-status-projection.spec.md` (Behavior 6; Error Cases table; Acceptance Criteria 6-7)
- Source files (full read): `phase_ready.py`, `phase_blocked.py` (CLI shape), `backends/factory.py` (`resolve_backend`), `backends/errors.py`
- Constitution: Coding Standards — "CLIs: argv-style flags, a `--dry-run` that writes nothing, and a structured JSON summary on stdout"; "Path safety"

### Task 5 Context (fixture-target test)
- Spec: `backend-status-projection.spec.md` (Acceptance Criterion 8 — fixture-target)
- Source files (full read): `tests/test_frontier_fixture_target.py` (staging→order_summary pattern), `contracts/migration-phases.yaml`, `backends/fake.py`
- Charter: Quality Attributes — "Fixture-target verification (charter-level, inherited by ALL specs)"

---

## Parallelization

- Group A (sequential): Task 1 → Task 2 → Task 3 (all author/extend `backend_projection.py`; shared file)
- Group B (sequential, depends on A): Task 4 (CLI wraps the library) → Task 5 (fixture-target exercises the CLI)

Task 5 depends on Task 4; Task 4 depends on Tasks 1-3. There is no parallelizable independent group — the projection library is a single cohesive file built incrementally.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Status + blocked-reason projector | medium | unit | — | 2 create (lib + test) |
| 2 | Edge projector (sync_edges convergence) | medium | unit | Task 1 | 0 create, 1 modify (+ test) |
| 3 | Idempotency diff (no-op on unchanged) | small | unit | Task 1, Task 2 | 0 create, 1 modify (+ test) |
| 4 | `project_status` CLI driver | medium | unit | Task 1, Task 2, Task 3 | 1 create (+ test) |
| 5 | Fixture-target projection test | medium | unit | Task 4 | 1 create (test) |

---

## Task Structure

### Task 1: Status + blocked-reason projector [specialist: none]

**Charter capability:** Backend status projection
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/backend_projection.py`
- Test: `extensions/data-migration/engine/tests/test_backend_projection.py`

**Tests:** `extensions/data-migration/engine/tests/test_backend_projection.py`

**Context to load:** `dependency_graph.py`, `backends/roles.py` (`StatusSink`), `backends/types.py` (`PhaseState`, `BlockedReason`, `validate_entity_id`), `backends/fake.py` (`call_log`).

Build the desired-status derivation and the per-entity status projection. For each entity, derive `(current_phase, state)`: `state = "done"` iff the phase-reached probe reports the current phase reached, else `"in-progress"`; `"blocked"` when the entity is in `phase_blocked` (reuse `dependency_graph.compute_blocked`). Map each `phase_blocked` reason (`upstream-not-ready`, `dangling-upstream`, `no-driver`) to `state="blocked"` + the enumerated `BlockedReason` code passed verbatim to `set_blocked_reason`. Validate every entity id via `validate_entity_id` (≤128-char bound). Clearing a blocker must remove the reason on the next projection.

- [ ] **Write failing test** — `test_status_done_when_phase_reached`, `test_status_in_progress_when_not_reached`, `test_blocked_maps_each_reason_verbatim`, `test_clear_blocker_on_next_projection`. Assert against `FakeBackend.call_log` that `upsert_status(entity_id, phase, state)` and `set_blocked_reason(entity_id, <enumerated code>)` are called with the expected values; assert ids are validated/bounded.

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_backend_projection.py`
Expected: FAIL — `No module named 'backend_projection'` / `derive_desired_status not defined`.

- [ ] **Implement** — `derive_desired_status(contract, source, project_root, log_dir, gate_phase) -> dict[entity_id, (phase, state, reason|None)]` and `project_status_for(sink, desired)` that calls `upsert_status` then `set_blocked_reason` for blocked entities. Reuse `compute_blocked` for the blocked set + reason and `current_phase` for the reached phase; decide done vs in-progress via the probe (inject a probe callable so tests stay subprocess-free).

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_backend_projection.py`
Expected: PASS

- [ ] **Commit**

Branch (if not already created): `feat/migration-engine/backend-status-projection`

```bash
git add extensions/data-migration/engine/backend_projection.py extensions/data-migration/engine/tests/test_backend_projection.py
git commit -m "feat(migration-engine): project per-entity phase status + blocked reasons via StatusSink"
```

### Task 2: Edge projector (sync_edges convergence) [specialist: none]

**Charter capability:** Backend status projection
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Modify: `extensions/data-migration/engine/backend_projection.py`
- Test: `extensions/data-migration/engine/tests/test_backend_projection.py`

**Tests:** `extensions/data-migration/engine/tests/test_backend_projection.py`

**Context to load:** `dependency_graph.derive_edges`, `backends/types.py` (`DependencyEdge`), `backends/fake.py` (`sync_edges`, `edges()`).

Add edge projection: derive the `depends_on` edge set via `dependency_graph.derive_edges` (topology only — `{from,to}`, dropping `required_upstream_phase`), compare to the backend's current edge set, and call `sync_edges(edges)` to converge (add missing, remove stale). Build the current-edge view from `source.list_entities()` (`upstreams` → derived edges) so the diff is computed without a backend-specific read.

- [ ] **Write failing test** — `test_sync_edges_topology_only` (asserts payload entries are `{from,to}` with no phase field), `test_edges_converge_add_and_remove` (backend has a stale edge + is missing a derived edge; after projection the synced set equals the derived set).

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_backend_projection.py`
Expected: FAIL — `project_edges not defined`.

- [ ] **Implement** — `derive_desired_edges(source)` and `project_edges(sink, source, desired_edges)` that calls `sync_edges` only when the derived set differs from the current set.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_backend_projection.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backend_projection.py extensions/data-migration/engine/tests/test_backend_projection.py
git commit -m "feat(migration-engine): converge depends_on edges via sync_edges (topology only)"
```

### Task 3: Idempotency diff (no-op on unchanged) [specialist: none]

**Charter capability:** Backend status projection
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1, Task 2
**Files:**
- Modify: `extensions/data-migration/engine/backend_projection.py`
- Test: `extensions/data-migration/engine/tests/test_backend_projection.py`

**Tests:** `extensions/data-migration/engine/tests/test_backend_projection.py`

**Context to load:** `backends/fake.py` (`list_entities`, `call_log`, `edges()`), the Task 1-2 derivations.

Wire a top-level `project(contract, source, sink, project_root, log_dir, gate_phase, *, probe)` that runs status + edge projection and suppresses no-op mutations: `upsert_status` / `set_blocked_reason` are skipped when the backend's current `(phase, state, reason)` for an entity already matches the desired value; `sync_edges` is skipped when the derived edge set equals the current set. A second run with no lifecycle change must issue zero status/edge mutations (verified against the fake sink's `call_log`). Return a summary dict (counts of status/reason/edge mutations) for the CLI.

- [ ] **Write failing test** — `test_second_run_is_noop` (project twice with no intervening change; assert the second run's `call_log` delta has zero `upsert_status`/`set_blocked_reason`/`sync_edges` entries), `test_changed_entity_only_mutates_that_entity`.

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_backend_projection.py`
Expected: FAIL — `project not defined` / second run still mutates.

- [ ] **Implement** — diff desired vs current (read current via `source.list_entities()` `state`/`phase_status`/`blocked_reason` fields and `edges()`); emit only changed calls; return the summary.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_backend_projection.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backend_projection.py extensions/data-migration/engine/tests/test_backend_projection.py
git commit -m "feat(migration-engine): make projection idempotent (no-op on unchanged state)"
```

### Task 4: `project_status` CLI driver [specialist: none]

**Charter capability:** Backend status projection
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1, Task 2, Task 3
**Files:**
- Create: `extensions/data-migration/engine/project_status.py`
- Test: `extensions/data-migration/engine/tests/test_project_status_cli.py`

**Tests:** `extensions/data-migration/engine/tests/test_project_status_cli.py`

**Context to load:** `phase_ready.py` / `phase_blocked.py` (CLI shape), `backends/factory.py` (`resolve_backend`), `backends/errors.py` (`BACKEND_PROJECTION_ERROR`, `STATUS_SINK_UNAVAILABLE`).

Author the thin CLI: `run(args, *, source=None, sink=None)`, `_build_parser` (`--project-root`, `--contract`, `--log-dir`, `--backend`, `--dry-run`), `main` mapping named errors to stderr + exit code. Resolve the backend via `resolve_backend` (one adapter instance serving both `EntitySource` and `StatusSink`); the contract path is screened by `load_contract` (`PathEscape`/`PATH_ESCAPE`, exit 2). On a `StatusSink` call failure, emit `BACKEND_PROJECTION_ERROR:<entity-or-edge>` (key + sink error *code/type* only — never the raw backend message/credentials) and exit 2, having mutated the lifecycle log not at all. If the sink cannot be resolved, fail fast `STATUS_SINK_UNAVAILABLE` (exit 2). `--dry-run` computes the diff and prints the JSON summary of would-be mutations but issues zero `StatusSink` writes. Success prints a JSON summary and exits 0.

- [ ] **Write failing test** — `test_cli_projects_and_summarizes`, `test_dry_run_writes_nothing` (assert empty `call_log` + summary printed), `test_backend_projection_error_exit_2` (inject a sink whose `upsert_status` raises; assert stderr `BACKEND_PROJECTION_ERROR:` with the entity key and NO raw message, exit 2), `test_path_escape_exit_2`.

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_project_status_cli.py`
Expected: FAIL — `No module named 'project_status'`.

- [ ] **Implement** — `project_status.py` wrapping `backend_projection.project`, with `--dry-run` short-circuiting writes and the error mapping above.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_project_status_cli.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/project_status.py extensions/data-migration/engine/tests/test_project_status_cli.py
git commit -m "feat(migration-engine): add project_status CLI (argv + --dry-run + JSON summary)"
```

### Task 5: Fixture-target projection test [specialist: none]

**Charter capability:** Backend status projection (fixture-target verification — charter non-negotiable)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 4
**Files:**
- Create: `extensions/data-migration/engine/tests/test_projection_fixture_target.py`

**Tests:** `extensions/data-migration/engine/tests/test_projection_fixture_target.py`

**Context to load:** `tests/test_frontier_fixture_target.py` (staging→order_summary staging helpers), `contracts/migration-phases.yaml`, `backends/fake.py`.

Mirror the frontier fixture-target setup: three `ingestion_pipeline` staging entities upstream of `transformation_pipeline:order_summary`, against the real reference contract (`default_required_upstream_phase: VERIFY`). With staging held below VERIFY (so `order_summary` is `upstream-not-ready`/blocked), project to a `FakeBackend` and assert the expected `upsert_status` / `set_blocked_reason` / `sync_edges` calls (per Acceptance Criterion 8). Then assert a re-run with no lifecycle change is a no-op (zero new mutations in `call_log`).

- [ ] **Write failing test** — `test_fixture_projection_calls` (asserts the concrete `upsert_status`/`set_blocked_reason`/`sync_edges` calls over the eval entity set with `order_summary` blocked on staging), `test_fixture_projection_rerun_noop`.

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_projection_fixture_target.py`
Expected: FAIL — test asserts on not-yet-wired projection output (or import of new module).

- [ ] **Implement** — only test code; the projection library/CLI from Tasks 1-4 satisfy it. Stamp staging via `append_transition`, register entities on the `FakeBackend`, drive `project_status.run` (or `backend_projection.project`) and assert on `call_log`.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_projection_fixture_target.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/tests/test_projection_fixture_target.py
git commit -m "test(migration-engine): fixture-target projection over adev-migrations-eval entity set"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/engine/`)
- Lint passes: `ruff check .`
- All acceptance criteria from spec satisfied — in particular: status mapping (AC1), enumerated blocked reasons verbatim + bounded (AC2), topology-only edges (AC3), edge convergence (AC4), idempotent no-op (AC5), single-writer (AC6), error surfacing with no raw backend message (AC7/Behavior 6), and the fixture-target check over `adev-migrations-eval` (AC8)
