
# Implementation Plan: Backend Interfaces — roles, data shapes, resolution, fake adapter, conformance suite

> **Methodology:** adev
> **Charter:** .context-index/specs/features/task-backends/charter.md
> **Spec:** .context-index/specs/features/task-backends/backend-interfaces.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-03)
> **Platform:** adev extension (Claude Code plugin), Python 3.11+, stdlib-first (pytest, ruff)

**Goal:** Build the backend abstraction's contract surface — the three role interfaces (`EntitySource`, `StatusSink`, `EntityRegistrar`), the cross-adapter data shapes (`EntityRecord`, `DependencyEdge`), the `resolve_backend(config)` factory, the in-memory fake adapter, and the reusable adapter-conformance suite — that the engine and skills depend on while concrete adapters implement.

**Architecture:** Per the orientation, the backend abstraction lives under `extensions/data-migration/engine/backends/` as a stdlib-first Python package. This spec is foundational: it establishes the package (`__init__.py`), the role/protocol definitions and dataclasses, a shared error-code module honoring the engine-wide exit-code convention (0/1/2/3), entity-id validation, the `resolve_backend` factory, the fake in-memory adapter with a recorded call log, and a parametrized conformance suite that any adapter (fake, adev-native, beads) must pass — including the charter-mandated `adev-migrations-eval` fixture round-trip. Concrete adapters (adev-native, beads) are built in sibling specs against these contracts.

---

## File Structure

**Create:**
- `extensions/data-migration/engine/backends/__init__.py` — Package init; re-exports the public surface (roles, shapes, `resolve_backend`, error codes)
- `extensions/data-migration/engine/backends/errors.py` — Named error codes + exit-code convention (`UNKNOWN_BACKEND`, `INVALID_ENTITY_ID`, `INVALID_STATE`) raised as a `BackendError(code, message, exit_code)`
- `extensions/data-migration/engine/backends/types.py` — `EntityRecord` / `DependencyEdge` dataclasses, the `PhaseState` / `BlockedReason` enums, and entity-id validation (`validate_entity_id`)
- `extensions/data-migration/engine/backends/roles.py` — `EntitySource` / `StatusSink` / `EntityRegistrar` Protocols + the `RegisterResult` / `EdgeResult` result shapes + the `BackendAdapter` aggregate Protocol
- `extensions/data-migration/engine/backends/fake.py` — In-memory `FakeBackend` implementing all three roles with a recorded call log
- `extensions/data-migration/engine/backends/factory.py` — `resolve_backend(config)` factory + `BackendConfig` shape
- `extensions/data-migration/engine/backends/conformance.py` — Reusable parametrized adapter-conformance suite (a callable/mixin a per-adapter test imports and runs)
- `extensions/data-migration/engine/backends/tests/__init__.py` — Test package init
- `extensions/data-migration/engine/backends/tests/test_types.py` — Tests for shapes + entity-id validation
- `extensions/data-migration/engine/backends/tests/test_factory.py` — Tests for `resolve_backend` resolution + `UNKNOWN_BACKEND`
- `extensions/data-migration/engine/backends/tests/test_fake.py` — Direct unit tests for the fake's call log + role behaviors
- `extensions/data-migration/engine/backends/tests/test_conformance_fake.py` — Runs the conformance suite against the fake, including the `adev-migrations-eval` fixture round-trip

**Modify:**
- _(none — greenfield package)_

**Reference (read, do not modify):**
- `.context-index/specs/features/task-backends/backend-interfaces.spec.md` — The behavioral contract (signatures, error codes, fixture-target)
- `.context-index/specs/features/task-backends/charter.md` — Capability Map + fixture-target quality attribute
- `.context-index/orientation/architecture.md` — Intended `engine/backends/` layout, stdlib-first boundary
- `fixtures/adev-migrations-eval/dbt_project/models/` — The fixture entity set (`stg_customers/orders/products`, `order_summary`) and `stg_* → order_summary` lineage

---

## Context Packets

### Task 1 Context (errors + exit-code convention)
- Spec: `backend-interfaces.spec.md` (Error Cases table; "Fail visibly, never silently" principle; exit-code convention 0/1/2/3)
- Charter: `charter.md` (capability: Role interfaces — error surface)
- Constitution: Principle 6 (fail visibly, named error codes)

### Task 2 Context (data shapes + id validation)
- Spec: `backend-interfaces.spec.md` (`EntityRecord`/`DependencyEdge` definitions; id regex `^[a-z][a-z0-9_]*$` : `^[a-z0-9_\-]+$`; `INVALID_ENTITY_ID` bounded to 128 chars)
- Charter: `charter.md` (Domain Model: EntityRecord, DependencyEdge; `<entity_type>:<slug>` cross-adapter key)
- Source files: `errors.py` (from Task 1, full read)

### Task 3 Context (role Protocols + result shapes)
- Spec: `backend-interfaces.spec.md` (Role interfaces normative block; `RegisterResult.unchanged`; `EdgeResult`)
- Charter: `charter.md` (Interface Contracts: Exposed APIs)
- Source files: `types.py` (Task 2, full read)

### Task 4 Context (fake adapter + call log)
- Spec: `backend-interfaces.spec.md` (Behaviors block; Postconditions: call log records every mutating call; `set_blocked_reason` enumerated codes; `INVALID_STATE`)
- Charter: `charter.md` (capability: Fake adapter; Observability quality attribute)
- Source files: `roles.py`, `types.py`, `errors.py` (Tasks 1-3, full read for roles/types)

### Task 5 Context (idempotency + edge convergence)
- Spec: `backend-interfaces.spec.md` (idempotency criteria; `sync_edges` converges — add missing, remove stale; dedupe by `id` / `{from,to}`)
- Charter: `charter.md` (Invariants: idempotent writes; capability: Idempotent writes)
- Source files: `fake.py` (Task 4, full read)

### Task 6 Context (resolve_backend factory)
- Spec: `backend-interfaces.spec.md` (`resolve_backend` behavior; `UNKNOWN_BACKEND:<name>` exit 2; `backend ∈ {fake, adev-native, beads}`)
- Charter: `charter.md` (capability: Adapter resolution; BackendConfig domain entity)
- Source files: `fake.py` (Task 4-5), `errors.py` (Task 1, signatures)

### Task 7 Context (conformance suite)
- Spec: `backend-interfaces.spec.md` (adapter-conformance suite criterion; round-trip/idempotency/convergence/id-format assertions; reusable against any adapter)
- Charter: `charter.md` (capability: Adapter-conformance suite; Testability quality attribute)
- Source files: `roles.py`, `types.py`, `fake.py` (full read for the shapes under test)

### Task 8 Context (fixture round-trip + wire conformance to fake)
- Spec: `backend-interfaces.spec.md` (fixture-target criterion: round-trip `adev-migrations-eval` entities + `stg_* → order_summary` edges through register → list → sync_edges → list)
- Charter: `charter.md` (Fixture-target verification quality attribute — charter-level, inherited)
- Source files: `conformance.py` (Task 7), `fake.py`, `factory.py`
- Reference: `fixtures/adev-migrations-eval/dbt_project/models/` (entity set + lineage)

---

## Parallelization

- Group A (sequential, foundation): Task 1 → Task 2 → Task 3 → Task 4 → Task 5 (shared/dependent files: errors → types → roles → fake → fake-idempotency)
- Group B (sequential, depends on A): Task 6 (factory — depends on fake) → Task 7 (conformance suite — depends on roles/types/fake) → Task 8 (fixture round-trip — depends on conformance + factory)

All tasks form a single dependency chain; minimal parallelism. Group B cannot start until the fake exists (Task 4/5). Tasks within each group run sequentially.

---

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Error codes + exit-code convention | small | unit | — | 2 create, 0 modify |
| 2 | Data shapes + entity-id validation | small | unit | Task 1 | 1 create, 0 modify |
| 3 | Role Protocols + result shapes | small | unit | Task 2 | 1 create, 0 modify |
| 4 | Fake adapter + recorded call log | medium | unit | Task 3 | 2 create, 0 modify |
| 5 | Idempotency + edge convergence | small | unit | Task 4 | 0 create, 1 modify |
| 6 | resolve_backend factory | small | unit | Task 5 | 1 create, 1 modify |
| 7 | Adapter-conformance suite | medium | unit | Task 3, Task 5 | 1 create, 0 modify |
| 8 | Fixture round-trip + wire conformance to fake | medium | unit | Task 7, Task 6 | 1 create, 0 modify |

---

## Task Structure

### Task 1: Error codes + exit-code convention [specialist: none]

**Charter capability:** Role interfaces (error surface)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/backends/__init__.py`
- Create: `extensions/data-migration/engine/backends/errors.py`
- Test: `extensions/data-migration/engine/backends/tests/__init__.py`, `extensions/data-migration/engine/backends/tests/test_types.py` (error-code cases added here; full type tests land in Task 2)

**Tests:** `extensions/data-migration/engine/backends/tests/test_types.py`

**Context to load:**
- `backend-interfaces.spec.md` (Error Cases table; exit-code convention 0/1/2/3)
- Constitution Principle 6 (fail visibly, named error codes)

- [ ] **Write failing test** — assert `BackendError(code, message, exit_code)` carries the code in its message as `CODE:detail`, exposes `.exit_code`, and that the module exposes the named constants `UNKNOWN_BACKEND`, `INVALID_ENTITY_ID`, `INVALID_STATE` each mapping to exit code 2.
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_types.py`. Expected: FAIL — `ModuleNotFoundError: backends.errors`.
- [ ] **Implement** — Create the `backends` package `__init__.py` (empty re-export stub for now) and `errors.py` with a `BackendError(Exception)` holding `code`, `message`, `exit_code` (default 2), a `__str__` rendering `CODE:message`, and the named error-code string constants.
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_types.py`. Expected: PASS.
- [ ] **Commit**

Branch (if not already created): `feat/task-backends/backend-interfaces`
```bash
git add extensions/data-migration/engine/backends/__init__.py extensions/data-migration/engine/backends/errors.py extensions/data-migration/engine/backends/tests/__init__.py extensions/data-migration/engine/backends/tests/test_types.py
git commit -m "feat(task-backends): add backend error codes and exit-code convention"
```

---

### Task 2: Data shapes + entity-id validation [specialist: none]

**Charter capability:** Role interfaces (data shapes)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Create: `extensions/data-migration/engine/backends/types.py`
- Test: `extensions/data-migration/engine/backends/tests/test_types.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_types.py`

**Context to load:**
- `backend-interfaces.spec.md` (`EntityRecord`/`DependencyEdge`; id regex `entity_type ^[a-z][a-z0-9_]*$` : `slug ^[a-z0-9_\-]+$`; `INVALID_ENTITY_ID` bounded to 128 chars)
- `charter.md` (Domain Model)
- `errors.py` (Task 1, full read)

- [ ] **Write failing test** — assert `validate_entity_id("stg:customers")` passes; ids violating the `<entity_type>:<slug>` format (no colon, bad entity_type charset, bad slug charset, leading digit in entity_type) raise `BackendError` with code `INVALID_ENTITY_ID` and exit 2; the echoed id in the message is bounded to 128 chars. Assert `EntityRecord(id, entity_type, upstreams)` and `DependencyEdge(from_, to)` construct, expose their fields, and are equality-comparable / hashable for edge dedupe (`{from,to}`).
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_types.py`. Expected: FAIL — `validate_entity_id`/`EntityRecord` not defined.
- [ ] **Implement** — In `types.py`: `EntityRecord` and `DependencyEdge` as frozen dataclasses (DependencyEdge hashable on `(from_, to)`); `PhaseState` enum (`done`, `blocked`, `in-progress`); `BlockedReason` enum (`upstream-not-ready`, `dangling-upstream`, `no-driver`); `validate_entity_id(id)` compiling the two-part regex and raising `BackendError(INVALID_ENTITY_ID, ...)` with a 128-char-bounded echo.
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_types.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/types.py extensions/data-migration/engine/backends/tests/test_types.py
git commit -m "feat(task-backends): add EntityRecord/DependencyEdge shapes and entity-id validation"
```

---

### Task 3: Role Protocols + result shapes [specialist: none]

**Charter capability:** Role interfaces
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Create: `extensions/data-migration/engine/backends/roles.py`
- Test: `extensions/data-migration/engine/backends/tests/test_types.py` (protocol-shape assertions)

**Tests:** `extensions/data-migration/engine/backends/tests/test_types.py`

**Context to load:**
- `backend-interfaces.spec.md` (Role interfaces normative block; `RegisterResult.unchanged`; `EdgeResult`)
- `charter.md` (Interface Contracts: Exposed APIs)
- `types.py` (Task 2)

- [ ] **Write failing test** — assert the three `Protocol`s (`EntitySource`, `StatusSink`, `EntityRegistrar`) and the aggregate `BackendAdapter` are importable and declare the spec's method names; assert `RegisterResult` exposes `created`/`unchanged` lists and `EdgeResult` exposes `created`/`unchanged`.
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_types.py`. Expected: FAIL — `backends.roles` import error.
- [ ] **Implement** — In `roles.py`: `runtime_checkable` `Protocol` classes for the three roles with the exact spec signatures; a `BackendAdapter` Protocol composing all three; `RegisterResult` and `EdgeResult` dataclasses. Update `backends/__init__.py` to re-export roles, shapes, and error codes.
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_types.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/roles.py extensions/data-migration/engine/backends/__init__.py extensions/data-migration/engine/backends/tests/test_types.py
git commit -m "feat(task-backends): add EntitySource/StatusSink/EntityRegistrar role Protocols and result shapes"
```

---

### Task 4: Fake adapter + recorded call log [specialist: none]

**Charter capability:** Fake adapter
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 3
**Files:**
- Create: `extensions/data-migration/engine/backends/fake.py`
- Test: `extensions/data-migration/engine/backends/tests/test_fake.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_fake.py`

**Context to load:**
- `backend-interfaces.spec.md` (Behaviors block; Postconditions; `set_blocked_reason` enumerated codes → `INVALID_STATE`; `upsert_status` state set)
- `charter.md` (Observability — call log)
- `roles.py`, `types.py`, `errors.py` (Tasks 1-3)

- [ ] **Write failing test** — assert `FakeBackend` implements all three roles: `register_entities` stores by id and `list_entities()` returns them with `upstreams[]`; `upsert_status(id, phase, state)` sets `phase_status`/`state` and rejects a state outside `{done,blocked,in-progress}` with `INVALID_STATE` exit 2; `set_blocked_reason(id, reason)` accepts an enumerated `BlockedReason` and rejects a non-enumerated reason with `INVALID_STATE` (no `INVALID_REASON`); every mutating call appends to `.call_log`; a malformed `entity_id` on any role method raises `INVALID_ENTITY_ID`.
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_fake.py`. Expected: FAIL — `FakeBackend` not defined.
- [ ] **Implement** — `FakeBackend` holding `_entities: dict[str, EntityRecord]`, `_edges: set[DependencyEdge]`, and `call_log: list`. Implement `register_entities`, `create_edges`, `list_entities`, `upsert_status`, `set_blocked_reason`, `sync_edges` (basic add/store; convergence + idempotency hardened in Task 5). Validate every entity_id via Task 2's helper; validate state/reason against the enums raising `INVALID_STATE`. Record each mutating call in `call_log`.
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_fake.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/fake.py extensions/data-migration/engine/backends/tests/test_fake.py
git commit -m "feat(task-backends): add in-memory FakeBackend with recorded call log"
```

---

### Task 5: Idempotency + edge convergence [specialist: none]

**Charter capability:** Idempotent writes
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 4
**Files:**
- Modify: `extensions/data-migration/engine/backends/fake.py`
- Test: `extensions/data-migration/engine/backends/tests/test_fake.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_fake.py`

**Context to load:**
- `backend-interfaces.spec.md` (idempotency criteria; `sync_edges` converges add-missing/remove-stale; dedupe by `id` / `{from,to}`; `RegisterResult.unchanged`)
- `charter.md` (Invariants: idempotent writes, no churn)
- `fake.py` (Task 4)

- [ ] **Write failing test** — assert re-`register_entities` of an existing id updates in place (no duplicate) and reports it in `RegisterResult.unchanged`; duplicate `create_edges({from,to})` is a no-op reported in `EdgeResult.unchanged`; `upsert_status` with identical values is idempotent (no churn); `sync_edges(new_set)` makes the stored edges equal `new_set` (adds missing, removes stale — NOT additive-only); clearing a blocked status via `upsert_status` to a non-blocked state removes the stored `blocked_reason`.
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_fake.py`. Expected: FAIL — duplicates appear / `sync_edges` is additive-only / `unchanged` empty.
- [ ] **Implement** — Harden `register_entities` (dedupe by id, populate `unchanged`), `create_edges` (dedupe `{from,to}`, populate `unchanged`), `upsert_status` (no-op on unchanged values; clear `blocked_reason` when state leaves `blocked`), and `sync_edges` (compute add/remove diff so the stored set converges to the argument).
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_fake.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/fake.py extensions/data-migration/engine/backends/tests/test_fake.py
git commit -m "feat(task-backends): make fake writes idempotent and converge sync_edges"
```

---

### Task 6: resolve_backend factory [specialist: none]

**Charter capability:** Adapter resolution
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 5
**Files:**
- Create: `extensions/data-migration/engine/backends/factory.py`
- Modify: `extensions/data-migration/engine/backends/__init__.py`
- Test: `extensions/data-migration/engine/backends/tests/test_factory.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_factory.py`

**Context to load:**
- `backend-interfaces.spec.md` (`resolve_backend` behavior; `UNKNOWN_BACKEND:<name>` exit 2; `backend ∈ {fake, adev-native, beads}`)
- `charter.md` (Adapter resolution; BackendConfig)
- `fake.py` (Tasks 4-5), `errors.py` (Task 1)

- [ ] **Write failing test** — assert `resolve_backend({"backend": "fake"})` returns a `FakeBackend` satisfying the `BackendAdapter` protocol; an unknown backend raises `BackendError` with code `UNKNOWN_BACKEND`, message `UNKNOWN_BACKEND:<name>`, exit 2; `adev-native` / `beads` names are recognized as valid registry keys (resolution may raise `NotImplementedError` until those adapters land, but MUST NOT raise `UNKNOWN_BACKEND`).
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_factory.py`. Expected: FAIL — `resolve_backend` not defined.
- [ ] **Implement** — `factory.py` with a `BackendConfig` shape (at least `backend`), a registry mapping `{fake → FakeBackend, adev-native → <deferred>, beads → <deferred>}`, and `resolve_backend(config)` returning the instantiated adapter or raising `UNKNOWN_BACKEND:<name>` for an unrecognized name. Re-export `resolve_backend`/`BackendConfig` from `__init__.py`.
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_factory.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/factory.py extensions/data-migration/engine/backends/__init__.py extensions/data-migration/engine/backends/tests/test_factory.py
git commit -m "feat(task-backends): add resolve_backend factory with UNKNOWN_BACKEND guard"
```

---

### Task 7: Adapter-conformance suite [specialist: none]

**Charter capability:** Adapter-conformance suite
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 3, Task 5
**Files:**
- Create: `extensions/data-migration/engine/backends/conformance.py`
- Test: `extensions/data-migration/engine/backends/tests/test_conformance_fake.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_conformance_fake.py`

**Context to load:**
- `backend-interfaces.spec.md` (adapter-conformance criterion; idempotency/convergence/round-trip/id-format assertions; reusable against any adapter)
- `charter.md` (Testability quality attribute)
- `roles.py`, `types.py`, `fake.py`

- [ ] **Write failing test** — `test_conformance_fake.py` imports the conformance suite and runs it against a fresh `FakeBackend`, asserting all generic contracts hold: register/list round-trip, entity dedupe + `RegisterResult.unchanged`, edge dedupe, `sync_edges` convergence (add-missing/remove-stale), `upsert_status` idempotency, `set_blocked_reason` enumerated-code acceptance + `INVALID_STATE` rejection, and `INVALID_ENTITY_ID` on malformed ids.
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_conformance_fake.py`. Expected: FAIL — `backends.conformance` not defined.
- [ ] **Implement** — `conformance.py` exposing a reusable suite (a `run_conformance(make_adapter)` function and/or a `ConformanceMixin` test base) that takes an adapter factory and asserts every role contract above. It MUST be adapter-agnostic — no fake-specific assumptions beyond the role interfaces (the fake's `call_log` is not asserted here).
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_conformance_fake.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/conformance.py extensions/data-migration/engine/backends/tests/test_conformance_fake.py
git commit -m "feat(task-backends): add reusable adapter-conformance suite"
```

---

### Task 8: Fixture round-trip + wire conformance to fake [specialist: none]

**Charter capability:** Adapter-conformance suite (fixture-target verification)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 7, Task 6
**Files:**
- Create: _(extends)_ `extensions/data-migration/engine/backends/tests/test_conformance_fake.py` (add the fixture-target case)
- Test: `extensions/data-migration/engine/backends/tests/test_conformance_fake.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_conformance_fake.py`

**Context to load:**
- `backend-interfaces.spec.md` (fixture-target acceptance criterion: round-trip the eval entity set + `stg_* → order_summary` edges through register → list → sync_edges → list)
- `charter.md` (Fixture-target verification — charter-level, inherited by ALL specs)
- `conformance.py` (Task 7), `factory.py` (Task 6), `fake.py`
- Reference: `fixtures/adev-migrations-eval/dbt_project/models/` (`stg_customers/orders/products`, `order_summary`; `stg_* → order_summary` lineage)

- [ ] **Write failing test** — resolve the fake via `resolve_backend({"backend":"fake"})`, register the eval entity set (`model:stg_customers`, `model:stg_orders`, `model:stg_products`, `model:order_summary`) and the three `stg_* → order_summary` `DependencyEdge`s, then assert: `list_entities()` returns exactly the four entities with their `upstreams[]`; the edge set after `create_edges` equals the three edges; and `sync_edges` with a reduced set converges (a removed `stg_* → order_summary` edge disappears on re-list). This is the charter-mandated fixture-target check.
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_conformance_fake.py`. Expected: FAIL — fixture round-trip assertions not yet satisfied (test references new fixture helper/data).
- [ ] **Implement** — Add the fixture entity/edge constants (or a small loader) and the round-trip test exercising register → list → create_edges → sync_edges → list against the fake. Keep the fixture data definition reusable so the adev-native and beads specs can reuse it via the conformance suite.
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_conformance_fake.py`. Expected: PASS. Then run the full suite: `pytest -q extensions/data-migration/engine/backends/` — all green.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/tests/test_conformance_fake.py
git commit -m "feat(task-backends): round-trip the adev-migrations-eval fixture through the fake"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (full suite green, including `extensions/data-migration/engine/backends/`)
- Lint passes: `ruff check .`
- Type/contract check: role `Protocol`s satisfied by `FakeBackend` (asserted via `runtime_checkable` in tests; no separate typecheck command configured)
- All acceptance criteria from `backend-interfaces.spec.md` satisfied, including the charter-mandated `adev-migrations-eval` fixture round-trip (Task 8)

> No `governance/gates.yaml` present — using constitution Quality Gates (`pytest -q`, `ruff check .`).
