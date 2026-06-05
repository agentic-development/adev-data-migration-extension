# Implementation Plan: Dependency Graph and Frontier — edges, readiness gate, phase_ready / phase_blocked / phase_backlog

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-engine/charter.md
> **Spec:** .context-index/specs/features/migration-engine/dependency-graph-and-frontier.spec.md
> **Review:** PASS (2026-06-03, rev 2 re-review; last-reviewed-revision 3)
> **Platform:** Python 3.11+, stdlib-first, PyYAML (already declared), pytest

**Goal:** Build the cross-entity layer over the existing per-entity engine — derive the `depends_on` graph from declared upstreams, gate downstream readiness on every upstream reaching the contract's global `default_required_upstream_phase`, and emit the three read-only views the orchestrator dispatches from: `phase_ready` (the dispatchable frontier), `phase_blocked` (the not-ready set grouped by classified reason), and `phase_backlog` (an entity's remaining phase chain).

**Architecture:** A new `dependency_graph.py` library reads the entity set + upstream edges through the `backends.EntitySource` role (never a concrete backend), materializes `{from: downstream, to: upstream}` `DependencyEdge`s, runs an entity-count guard then a DFS cycle check, and exposes a phase-reached comparator built on the contract's ordered phase enums (the normalized `index` field). Three thin CLI modules (`phase_ready.py`, `phase_blocked.py`, `phase_backlog.py`) wrap it, each calling the existing `next_action`/`get_phase` resolvers per entity and emitting a structured JSON summary on stdout under the engine-wide exit-code convention (0 success/affirmative, 2 named fail-fast). All three are read-only and recompute from disk every call. Named errors reuse `lifecycle_errors.LifecycleError` and add two new codes (`DEPENDENCY_CYCLE`, `ENTITY_SET_TOO_LARGE`); `ENTITY_SOURCE_UNAVAILABLE` is added to `backends/errors.py` symmetric with the existing `STATUS_SINK_UNAVAILABLE`. Path safety, bounded-echo, and `{from,to}` edge shape are reused unchanged from the already-implemented engine.

**Review notes addressed:** The review PASS carries one non-blocking advisory (the charter's `DependencyEdge` Domain-Model row still lists a per-edge `required_upstream_phase`, v1-aspirational). This plan honors the spec's v1 contract — a **single global** `default_required_upstream_phase` applied to every edge, no per-edge override — and does not touch the charter row (charter edits require human approval; left for a future alignment pass).

---

## File Structure

All paths are relative to the repo root. Engine modules live flat in `extensions/data-migration/engine/` (no package `__init__.py`; pytest inserts the engine root on `sys.path`, mirroring `next_action.py`/`get_phase.py`).

**Create:**
- `extensions/data-migration/engine/dependency_graph.py` — Cross-entity library: read entities via `EntitySource`, materialize `{from,to}` edges, entity-count guard, DFS cycle detection (bounded id list), ordered-phase comparator (`phase_reached_at_least`), and the three view-computation functions (`compute_ready`, `compute_blocked`, `compute_backlog`).
- `extensions/data-migration/engine/phase_ready.py` — `phase_ready` CLI: emit the dispatchable `(entity, next_phase)` frontier as JSON.
- `extensions/data-migration/engine/phase_blocked.py` — `phase_blocked` CLI: emit not-ready entities grouped into counted reason sets (`dangling_upstreams[]`, `no_driver[]`, `upstream_not_ready[]`) with precedence.
- `extensions/data-migration/engine/phase_backlog.py` — `phase_backlog` CLI: emit one entity's ordered remaining phases (current→terminal) and chain length.
- `extensions/data-migration/engine/tests/test_dependency_graph.py` — Library unit tests (edge derivation, cycle detection + bounded list, entity-count guard, phase-reached comparator).
- `extensions/data-migration/engine/tests/test_phase_ready.py` — `phase_ready` CLI tests (frontier membership, terminal exclusion, readiness-gate hold/release, idempotent byte-identical reads).
- `extensions/data-migration/engine/tests/test_phase_blocked.py` — `phase_blocked` CLI tests (each reason, precedence ordering, counted reason sets, `no-driver` exit-3 caught, dangling-upstream bounded id, exit 0 on tolerated faults).
- `extensions/data-migration/engine/tests/test_phase_backlog.py` — `phase_backlog` CLI tests (remaining chain, chain length, terminal entity → empty chain).
- `extensions/data-migration/engine/tests/test_frontier_fixture_target.py` — **Fixture-target**: over the `adev-migrations-eval` entity set (`stg_customers/orders/products` → `order_summary`), staging-not-verified gate holds `order_summary` out of `phase_ready` and into `phase_blocked` `upstream-not-ready`; staging-verified releases it into the frontier.

**Modify:**
- `extensions/data-migration/engine/lifecycle_errors.py` — Add `DEPENDENCY_CYCLE` and `ENTITY_SET_TOO_LARGE` named-code constants (both exit 2) and list them in `__all__`.
- `extensions/data-migration/engine/backends/errors.py` — Add `ENTITY_SOURCE_UNAVAILABLE` constant, symmetric with the existing `STATUS_SINK_UNAVAILABLE` (the review's `*_UNAVAILABLE` symmetry requirement).

**Reference (read, do not modify):**
- `extensions/data-migration/engine/next_action.py` — Per-entity tagged-union resolver (`ready`/`terminal`/`unresolved`); `phase_ready`/`phase_blocked` call its logic per entity. Follow its argparse + `main`/`run` + exit-code-mapping shape.
- `extensions/data-migration/engine/get_phase.py` — Entity-filtered current-phase read; reused to read each upstream's current phase for the gate. Follow its CLI shape.
- `extensions/data-migration/engine/phase_contract.py` — `load_contract`; phases are normalized with an `index` (list order = enum order) and `dependencies.default_required_upstream_phase` is validated to be a known phase. Build the phase-reached comparator and backlog chain from the ordered `phases[]`.
- `extensions/data-migration/engine/backends/roles.py` — `EntitySource.list_entities() -> [EntityRecord]`; read entities through this Protocol only.
- `extensions/data-migration/engine/backends/types.py` — `EntityRecord{id, entity_type, upstreams[]}`, `DependencyEdge{from_, to}` (frozen/hashable), `validate_entity_id` (bounded 128-char echo).
- `extensions/data-migration/engine/backends/factory.py` — `resolve_backend(config)` to obtain the `EntitySource`; the fixture test injects a `FakeBackend` populated with the eval entity set.
- `extensions/data-migration/engine/tests/test_next_action_fixture_target.py` — Follow this fixture-target test's `REPO_ROOT`/`EXT_ROOT`/`CONTRACT` path-resolution + scratch-log pattern.
- `extensions/data-migration/contracts/migration-phases.yaml` — Reference contract: `ingestion_pipeline` (ENUMERATE→LOAD→VERIFY) and `transformation_pipeline` (MODEL→GENERATE→BUILD→TEST); `dependencies.default_required_upstream_phase: VERIFY`.

## Context Packets

### Task 1 Context (new error codes)
- Spec: `dependency-graph-and-frontier.spec.md` (Error Cases table; `DEPENDENCY_CYCLE`, `ENTITY_SET_TOO_LARGE`, `ENTITY_SOURCE_UNAVAILABLE`).
- Charter: Invariant "Uniform exit codes (engine-wide)".
- Source files (full read): `lifecycle_errors.py` (add two codes, mirror existing constants); `backends/errors.py` (add `ENTITY_SOURCE_UNAVAILABLE` symmetric with `STATUS_SINK_UNAVAILABLE`).

### Task 2 Context (dependency_graph library)
- Spec: Behavioral Contract; Readiness gate; Behaviors block (cycle, oversize, edge shape, comparator).
- Source files: `backends/roles.py` (`EntitySource`), `backends/types.py` (`EntityRecord`, `DependencyEdge`, `validate_entity_id`), signatures of `phase_contract.py` (`load_contract`; normalized `phases[].index`; `dependencies.default_required_upstream_phase`).
- Task 1 output: `lifecycle_errors.DEPENDENCY_CYCLE`, `ENTITY_SET_TOO_LARGE`; `backends/errors.ENTITY_SOURCE_UNAVAILABLE`.
- Constitution: Principle 3 (backend-agnostic via interface), Principle 6 (fail visibly), Invariant "Tolerated faults are counted and surfaced".

### Task 3 Context (phase_ready CLI)
- Spec: `phase_ready` behavior + frontier/terminal-exclusion + idempotent-read criteria; Postcondition partition rule.
- Source files: `dependency_graph.py` (Task 2), `next_action.py` (`run`/tagged-union), `get_phase.py` (per-upstream phase read pattern), `backends/factory.py` (`resolve_backend`).
- Charter: capability `phase_ready` frontier; Observability (JSON summary on stdout).

### Task 4 Context (phase_blocked CLI)
- Spec: `phase_blocked` behaviors (each reason; precedence `dangling-upstream > no-driver > upstream-not-ready`); Postcondition "grouped by reason as counted, listed sets"; `no-driver` exit-3-caught criterion; dangling-upstream bounded-id criterion.
- Source files: `dependency_graph.py` (Task 2), `next_action.py` (catch per-entity `unresolved`/exit-3), `backends/types.py` (`validate_entity_id` bounded echo).

### Task 5 Context (phase_backlog CLI)
- Spec: `phase_backlog` behavior (ordered remaining phases current→terminal + count).
- Source files: `phase_contract.py` (ordered `phases[]`), `get_phase.py` (current phase), `next_action.next_phase` (successor walk).

### Task 6 Context (fixture-target frontier)
- Spec: Fixture-target acceptance criterion (`stg_*` → `order_summary`, gate hold/release).
- Source files: `test_next_action_fixture_target.py` (path/scratch-log pattern), `backends/fake.py` (`register_entities` to inject the eval entity set), `phase_ready.py`/`phase_blocked.py` (Tasks 3-4), `contracts/migration-phases.yaml` (`default_required_upstream_phase: VERIFY`).
- Reference: `fixtures/adev-migrations-eval/legacy/config.yaml` (entity names).

## Parallelization

- Group A (sequential): Task 1 → Task 2 (Task 2 imports Task 1's new error codes).
- Group B (depends on A): Task 3, Task 4, Task 5 all import the `dependency_graph` library from Task 2; they touch separate files and can run in parallel once Group A lands.
- Group C (depends on B): Task 6 imports `phase_ready` + `phase_blocked` (Tasks 3-4); runs last.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | New error codes (`DEPENDENCY_CYCLE`, `ENTITY_SET_TOO_LARGE`, `ENTITY_SOURCE_UNAVAILABLE`) | small | unit | — | 2 modify |
| 2 | `dependency_graph` library (edges, cycle, guard, comparator, views) | medium | unit | Task 1 | 1 create, 1 test |
| 3 | `phase_ready` CLI | small | unit | Task 2 | 1 create, 1 test |
| 4 | `phase_blocked` CLI | medium | unit | Task 2 | 1 create, 1 test |
| 5 | `phase_backlog` CLI | small | unit | Task 2 | 1 create, 1 test |
| 6 | Fixture-target frontier (stg_* → order_summary) | medium | unit | Tasks 3,4 | 1 test |

All tasks resolve to the `unit` strategy (the manifest declares no `test_strategies`; the spec declares no `test_strategy` or `infra_requirements`). Every test is an in-process pytest over an injected `FakeBackend` + the shipped reference contract + scratch lifecycle logs — no external system, credential, or network — so no Test Infrastructure Requirements section is emitted.

## Task Structure

### Task 1: New error codes [specialist: none]

**Charter capability:** Dependency-edge derivation + readiness gate / `phase_ready` / `phase_blocked` (shared error substrate); Invariant "Uniform exit codes (engine-wide)".
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/lifecycle_errors.py` (add `DEPENDENCY_CYCLE`, `ENTITY_SET_TOO_LARGE` + `__all__`)
- Modify: `extensions/data-migration/engine/backends/errors.py` (add `ENTITY_SOURCE_UNAVAILABLE`)
- Test: `extensions/data-migration/engine/tests/test_dependency_graph.py` (import smoke + render assertions)

**Tests:** `extensions/data-migration/engine/tests/test_dependency_graph.py`.

**Context to load:** `lifecycle_errors.py` (mirror existing constants), `backends/errors.py` (mirror `STATUS_SINK_UNAVAILABLE`).

- [ ] **Write failing test** — in `test_dependency_graph.py`, assert `from lifecycle_errors import DEPENDENCY_CYCLE, ENTITY_SET_TOO_LARGE` and `from backends.errors import ENTITY_SOURCE_UNAVAILABLE`, and that `str(LifecycleError(DEPENDENCY_CYCLE, "a,b")) == "DEPENDENCY_CYCLE:a,b"` with `exit_code == 2`.
- [ ] **Verify test fails** — `pytest -q extensions/data-migration/engine/tests/test_dependency_graph.py` → `ImportError`.
- [ ] **Implement** — add `DEPENDENCY_CYCLE = "DEPENDENCY_CYCLE"` and `ENTITY_SET_TOO_LARGE = "ENTITY_SET_TOO_LARGE"` to `lifecycle_errors.py` (both use the default exit 2 via `LifecycleError`) and add them to `__all__`; add `ENTITY_SOURCE_UNAVAILABLE = "ENTITY_SOURCE_UNAVAILABLE"` to `backends/errors.py` next to `STATUS_SINK_UNAVAILABLE` (and its `__all__` if present). No new error classes — reuse `LifecycleError` / `BackendError`.
- [ ] **Verify test passes** — `pytest -q extensions/data-migration/engine/tests/test_dependency_graph.py`.
- [ ] **Commit** — branch `feat/migration-engine/dependency-graph`; `git commit -m "feat(migration-engine): add dependency-graph error codes"`.

### Task 2: `dependency_graph` library [specialist: none]
**Depends on:** Task 1

**Charter capability:** "Cross-entity dependency model" — `depends_on` edges + readiness gate.
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/dependency_graph.py`
- Test: `extensions/data-migration/engine/tests/test_dependency_graph.py`

**Tests:** `extensions/data-migration/engine/tests/test_dependency_graph.py`.

**Context to load:** `backends/roles.py` (`EntitySource`), `backends/types.py` (`EntityRecord`, `DependencyEdge`, `validate_entity_id`), `phase_contract.py` (`load_contract`, normalized `phases[].index`, `dependencies.default_required_upstream_phase`), `lifecycle_errors.py` (Task 1 codes).

- [ ] **Write failing test** — drive the library directly with an injected `FakeBackend`:
  - `derive_edges(entities)` returns `{from: downstream, to: upstream}` `DependencyEdge`s, one per declared upstream (dedup by `(from_, to)`).
  - `check_entity_cap(entities, cap)`: at `len > cap` raises `LifecycleError(ENTITY_SET_TOO_LARGE, "<count>")` exit 2 **before** any edge build; at `len <= cap` is a no-op. (Default cap 10,000.)
  - `detect_cycle(edges)`: a self/2-cycle raises `LifecycleError(DEPENDENCY_CYCLE, "<≤10 ids +N more>")` exit 2; an acyclic graph returns cleanly. Assert the member list is bounded to ≤10 ids with a `+N more` suffix when >10.
  - `phase_reached_at_least(contract, entity_type, current, required)`: returns True iff `index(current) >= index(required)` in that type's ordered enum; `P_UNKNOWN` (no events) → False; an unknown `required` for the type → treat as not-reached (the contract loader already validates the global gate phase exists, so this is the per-type membership case).
- [ ] **Verify test fails** — `pytest -q .../tests/test_dependency_graph.py` → import/attribute error.
- [ ] **Implement** —
  - `load_entities(source)`: call `source.list_entities()`; wrap any raised backend failure as `BackendError(ENTITY_SOURCE_UNAVAILABLE, ...)` exit 2 (fail fast). Returns `list[EntityRecord]`.
  - `check_entity_cap(entities, cap=DEFAULT_ENTITY_CAP)`: `len(entities) > cap` → `LifecycleError(ENTITY_SET_TOO_LARGE, str(len))`. Call this first, before `derive_edges`.
  - `derive_edges(entities)`: for each entity and each `up` in `entity.upstreams`, yield `DependencyEdge(from_=entity.id, to=up)`; return the deduped set/list.
  - `detect_cycle(edges)`: build adjacency (downstream→upstreams), iterative DFS with a recursion-stack set; on a back-edge collect the cycle members, sort/bound to ≤10 ids and append `+<N> more` when truncated, raise `LifecycleError(DEPENDENCY_CYCLE, members)`.
  - `phase_index(contract, entity_type, phase)`: look up the normalized `phases[].index` for the type; `P_UNKNOWN` → -1; missing phase → `None`.
  - `phase_reached_at_least(...)`: compare indices; missing/unknown → False.
  - `compute_ready(contract, source, log_dir, project_root, gate_phase)`, `compute_blocked(...)`, `compute_backlog(contract, entity, ...)`: the per-entity computations the three CLIs call (factored here so the CLIs stay thin and the logic is unit-tested without argv). `compute_ready` includes an entity iff `next_action` is `ready`, its predecessor is reached, AND every upstream `phase_reached_at_least(gate_phase)`. `compute_blocked` partitions not-ready next-phase entities into `dangling_upstreams`/`no_driver`/`upstream_not_ready` by precedence. `compute_backlog` walks `next_phase` from the entity's current phase to terminal.
- [ ] **Verify test passes** — `pytest -q .../tests/test_dependency_graph.py`.
- [ ] **Commit** — `git commit -m "feat(migration-engine): add dependency-graph library (edges, gate, cycle, comparator)"`.

### Task 3: `phase_ready` CLI [specialist: none]
**Depends on:** Task 2

**Charter capability:** `phase_ready` frontier (cross-entity dispatchable frontier as structured JSON).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/phase_ready.py`
- Test: `extensions/data-migration/engine/tests/test_phase_ready.py`

**Tests:** `extensions/data-migration/engine/tests/test_phase_ready.py`.

**Context to load:** `dependency_graph.py` (Task 2), `next_action.py` (argparse + `main`/`run` + exit-mapping shape), `backends/factory.py` (`resolve_backend`).

- [ ] **Write failing test** — invoke `phase_ready.main([...])`/`run(args)` with an injected `FakeBackend`:
  - Returns exactly the `(entity, next_phase)` tuples whose `next_action.status == "ready"` AND predecessor reached AND every upstream ≥ gate phase; exit 0; JSON `{frontier: [{entity, next_phase}, ...]}`.
  - A `terminal` entity is **excluded** from the frontier (and is not reported as blocked).
  - An entity whose upstream has not reached the gate phase is **absent** from the frontier.
  - Two successive calls with no intervening `stamp` produce **byte-identical** stdout (idempotent read; sort the frontier deterministically).
- [ ] **Verify test fails** — `pytest -q .../tests/test_phase_ready.py`.
- [ ] **Implement** — argparse CLI: `--project-root`, `--contract`, `--log-dir`, plus backend selection (`--backend` / config, defaulting like the engine's other backend-consuming surfaces; tests inject a `FakeBackend`). `load_contract`; read the gate phase from `dependencies.default_required_upstream_phase`; `resolve_backend` → `EntitySource`; call `compute_ready`. Print a deterministically-sorted JSON `{frontier: [...]}` and exit 0. Map `LifecycleError`/`PathEscape`/`ContractError`/`BackendError` to `CODE:message` on stderr + their exit code (cycle/oversize/unavailable → 2, no partial frontier). Read-only.
- [ ] **Verify test passes** — `pytest -q .../tests/test_phase_ready.py`.
- [ ] **Commit** — `git commit -m "feat(migration-engine): add phase_ready frontier CLI"`.

### Task 4: `phase_blocked` CLI [specialist: none]
**Depends on:** Task 2

**Charter capability:** `phase_blocked` classifier (blocked set + classified reason).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/phase_blocked.py`
- Test: `extensions/data-migration/engine/tests/test_phase_blocked.py`

**Tests:** `extensions/data-migration/engine/tests/test_phase_blocked.py`.

**Context to load:** `dependency_graph.py` (Task 2), `next_action.py` (catch per-entity `unresolved`/exit-3), `backends/types.py` (`validate_entity_id` bounded echo).

- [ ] **Write failing test** — invoke `phase_blocked.main([...])`/`run(args)` with an injected `FakeBackend`:
  - An entity whose upstream has not reached the gate phase → in `upstream_not_ready[]` naming the blocking upstream(s).
  - An entity with a declared upstream that has **no registry entry** (or a bad id) → in `dangling_upstreams[]` with the missing id sanitized to printable, ≤128 chars; the rest of the output is unaffected.
  - An entity whose `next_action.status == "unresolved"` (exit 3) → in `no_driver[]`; the per-entity exit-3 is **caught** and does NOT set the process exit code (still exit 0).
  - A `terminal` entity is **excluded** entirely (not a blocked reason).
  - Precedence: an entity matching multiple reasons appears once, under `dangling-upstream > no-driver > upstream-not-ready`.
  - Output is grouped counted sets (`{dangling_upstreams:[...], no_driver:[...], upstream_not_ready:[...], counts:{...}}`); the CLI exits **0** (the query succeeded) even with blocked entries.
- [ ] **Verify test fails** — `pytest -q .../tests/test_phase_blocked.py`.
- [ ] **Implement** — argparse CLI mirroring Task 3. `compute_blocked` returns the three reason lists + counts. For each not-ready next-phase entity: resolve `next_action` (catch its `unresolved` per-entity → `no_driver`, never propagating exit 3); check upstream registry membership (missing → `dangling-upstream`, id via `validate_entity_id`/bounded echo); else gate check (upstream below gate → `upstream-not-ready`, naming the upstream). Apply precedence so each entity lands in exactly one list. Print the grouped JSON and exit 0. Hard faults (cycle, oversize, `ENTITY_SOURCE_UNAVAILABLE`, path escape) still fail fast exit 2 with no partial output. Read-only.
- [ ] **Verify test passes** — `pytest -q .../tests/test_phase_blocked.py`.
- [ ] **Commit** — `git commit -m "feat(migration-engine): add phase_blocked classifier CLI"`.

### Task 5: `phase_backlog` CLI [specialist: none]
**Depends on:** Task 2

**Charter capability:** `phase_backlog` / critical-path (remaining chain per entity; `--optimize` ordering input).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/phase_backlog.py`
- Test: `extensions/data-migration/engine/tests/test_phase_backlog.py`

**Tests:** `extensions/data-migration/engine/tests/test_phase_backlog.py`.

**Context to load:** `dependency_graph.py` (`compute_backlog`), `phase_contract.py` (ordered `phases[]`), `get_phase.py`/`next_action.next_phase` (current→successor walk).

- [ ] **Write failing test** — invoke `phase_backlog.main(["--entity", ...])`/`run(args)`:
  - For an entity at a mid-enum phase → JSON `{entity, remaining: [<phase>, ...], length: N}` listing phases from current (exclusive) to terminal (inclusive), in enum order; `length == len(remaining)`.
  - For an entity at `P_UNKNOWN` (no events) → remaining is the full ordered enum.
  - For a `terminal` entity (already at the last phase) → `remaining: []`, `length: 0`.
  - Idempotent: two calls with no intervening `stamp` → byte-identical stdout.
- [ ] **Verify test fails** — `pytest -q .../tests/test_phase_backlog.py`.
- [ ] **Implement** — argparse CLI: `--project-root`, `--contract`, `--log-dir`, `--entity` (single entity, like `get_phase`). `load_contract`; read current phase via the lifecycle log; `compute_backlog` walks `next_phase` from current (exclusive) to terminal (inclusive). Print `{entity, remaining, length}` exit 0. Map named errors to `CODE:message` + exit code. Read-only.
- [ ] **Verify test passes** — `pytest -q .../tests/test_phase_backlog.py`.
- [ ] **Commit** — `git commit -m "feat(migration-engine): add phase_backlog CLI"`.

### Task 6: Fixture-target frontier [specialist: none]
**Depends on:** Task 3, Task 4

**Charter capability:** Fixture-target verification (charter non-negotiable, inherited by all specs).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Test: `extensions/data-migration/engine/tests/test_frontier_fixture_target.py`

**Tests:** `extensions/data-migration/engine/tests/test_frontier_fixture_target.py`.

**Context to load:** `test_next_action_fixture_target.py` (path/scratch-log pattern), `backends/fake.py` (`register_entities`), `phase_ready.py`/`phase_blocked.py` (Tasks 3-4), `contracts/migration-phases.yaml` (`default_required_upstream_phase: VERIFY`).

- [ ] **Write failing test** — against the shipped reference `migration-phases.yaml`, a scratch `tmp_path` lifecycle dir, and a `FakeBackend` populated with the eval entity set — three `ingestion_pipeline` staging entities (`stg_customers`, `stg_orders`, `stg_products`) as upstreams of one `transformation_pipeline:order_summary`:
  1. **Gate held:** with staging stamped below `VERIFY` (e.g. at `LOAD`), `phase_ready` excludes `order_summary`'s gated next phase and `phase_blocked` reports `order_summary` in `upstream_not_ready[]` naming the un-verified staging entities.
  2. **Gate released:** stamp each staging entity to `VERIFY`; `phase_ready` now includes `order_summary`'s `(entity, next_phase)` tuple and `phase_blocked` no longer lists it.
  3. **Disjoint partition:** assert the frontier, the blocked next-phase set, and terminal entities are disjoint over the entity set (Postcondition).
- [ ] **Verify test fails** — `pytest -q .../tests/test_frontier_fixture_target.py` (before Tasks 3-4 wiring is complete / in isolation).
- [ ] **Implement** — no production code; assemble the gate-hold/gate-release scenario by registering the eval entities in a `FakeBackend`, stamping staging phases via the existing `stamp` CLI (or `append_transition`) into the scratch log, and invoking `phase_ready`/`phase_blocked` `run`/`main` against the reference contract + injected backend. Entity ids follow the fixture (`ingestion_pipeline:stg_customers`, etc.); upstream-not-verified vs verified is the single variable under test.
- [ ] **Verify test passes** — `pytest -q .../tests/test_frontier_fixture_target.py`.
- [ ] **Commit** — `git commit -m "test(migration-engine): fixture-target dependency frontier (stg_* gate order_summary)"`.

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/engine/`)
- Lint passes: `ruff check .`
- All acceptance criteria from the spec satisfied, including: edge derivation `{from,to}`; frontier membership + terminal exclusion; the three classified blocked reasons with precedence and counted reason sets; `no-driver` exit-3 caught without process-exit propagation; bounded dangling-upstream id echo; `phase_backlog` ordered remaining chain + length; `DEPENDENCY_CYCLE` (bounded ≤10 ids) and `ENTITY_SET_TOO_LARGE` fail-fast (exit 2, no partial frontier); idempotent byte-identical reads; and the fixture-target gate hold/release over `stg_*` → `order_summary`.

No `governance/gates.yaml` present; constitution Quality Gates apply.
