# Implementation Plan: adev-native Adapter — three backend roles over the adev task board

> **Methodology:** adev
> **Charter:** .context-index/specs/features/task-backends/charter.md
> **Spec:** .context-index/specs/features/task-backends/adev-native-adapter.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-03)
> **Platform:** adev extension (Claude Code plugin), Python 3.11+ (adapter) + Node.js ≥18 (board bridge), stdlib-first (pytest, ruff, node:test)

**Goal:** Implement the `adev-native` backend adapter — `EntitySource` + `StatusSink` + `EntityRegistrar` over adev's own task board (`tasks.json` via `getIssueManager`) — so a consumer on the adev-native backend gets the full migration board (entities as issues/epics, phase status as fields/labels, `depends_on` as issue dependency links) with zero extra infrastructure, passing the shared adapter-conformance suite unchanged.

**Architecture:** The adapter lives in `extensions/data-migration/engine/backends/` beside the fake. The engine and skills are Python and depend only on the role Protocols (`roles.py`); the adev issue board (`getIssueManager`/`tasks.json`) is a Node library. Mirroring the beads adapter's `shell=False` subprocess pattern, the Python adapter (`adev_native.py`) drives the board through a thin, stdlib-only Node bridge script (`adev_board_bridge.mjs`) invoked with argv (never string-join), which calls `getIssueManager(manifest, projectRoot)` and emits one JSON line per operation. The adapter maps `EntityRecord` ↔ one issue keyed `<entity_type>:<slug>`, `phase_status`/`state`/`blocked_reason` ↔ `phase:`/`phase-state:`/`blocked-reason:` fields/labels, and `DependencyEdge{from,to}` ↔ an issue dependency link (downstream→upstream via `addDependency`). All writes are idempotent (dedupe by keyed id and by `{from,to}`; `sync_edges` converges add-missing/remove-stale). Failures surface exactly one named code: `STATUS_SINK_UNAVAILABLE` when `getIssueManager` cannot be instantiated (missing manifest / unresolvable `tasks.backend`), `BACKEND_PROJECTION_ERROR:<entity-or-edge>` (suffix ≤128 chars, no raw exception/token) on a runtime board call, `INVALID_STATE` for a non-enumerated state/reason, and `INVALID_ENTITY_ID` for a malformed id — all exit 2. The factory's deferred `adev-native` slot (`factory.py`) is wired to the real adapter. Tests run only against a scratch/temp board, never a real project board, and the adapter is registered with the shared conformance suite plus the charter-mandated `adev-migrations-eval` fixture round-trip.

---

## File Structure

**Create:**
- `extensions/data-migration/engine/backends/adev_board_bridge.mjs` — Thin Node bridge: reads an op (argv + stdin JSON), calls `getIssueManager(manifest, projectRoot)`, performs `create`/`update`/`list`/`get`/`createEpic`/`addDependency`/`walkTree`, emits one JSON-line result; surfaces board errors as `{ "error": "<code>", ... }` without leaking raw stack/tokens
- `extensions/data-migration/engine/backends/adev_native.py` — `AdevNativeBackend` implementing all three roles; bridges to the board via `adev_board_bridge.mjs` (`subprocess`, `shell=False`, argv); entity↔issue keying, field/label mapping, link convergence, named-error mapping
- `extensions/data-migration/engine/backends/tests/test_adev_native.py` — Direct unit tests for the adapter: keying, field/label mapping, idempotency, edge convergence, and the four named-error paths (with the bridge stubbed / a scratch board)
- `extensions/data-migration/engine/backends/tests/test_conformance_adev_native.py` — Runs the shared `run_conformance` suite against `AdevNativeBackend` over a scratch board, plus the `adev-migrations-eval` fixture round-trip
- `extensions/data-migration/engine/backends/tests/scratch_board.py` — Test helper that provisions a temp project root with a minimal `manifest.yaml` (`tasks.backend: json`) + empty `tasks.json` and tears it down (scratch board only — never a real board)

**Modify:**
- `extensions/data-migration/engine/backends/factory.py:43-47` — Replace the deferred `adev-native` registry entry with the real `AdevNativeBackend` constructor (reading project-root / manifest from `BackendConfig`)
- `extensions/data-migration/engine/backends/__init__.py:23-38` — Re-export `AdevNativeBackend`
- `extensions/data-migration/engine/backends/factory.py:24-28` — Extend `BackendConfig` doc/keys for the adev-native connection settings (`project_root` / manifest path; credentials by name only)

**Reference (read, do not modify):**
- `extensions/data-migration/engine/backends/roles.py` — The role Protocols + `RegisterResult`/`EdgeResult` the adapter must satisfy
- `extensions/data-migration/engine/backends/types.py` — `EntityRecord`/`DependencyEdge`, `PhaseState`/`BlockedReason` enums, `validate_entity_id`
- `extensions/data-migration/engine/backends/errors.py` — `BackendError` + named codes + exit-code convention
- `extensions/data-migration/engine/backends/fake.py` — Reference implementation of the three roles (idempotency/convergence semantics to mirror)
- `extensions/data-migration/engine/backends/conformance.py` — The shared `run_conformance(make_adapter)` suite to reuse unchanged
- `~/.claude/plugins/cache/agentic-development/adev/<ver>/lib/issues/registry.mjs` — `getIssueManager(manifest, projectRoot)` entry point
- `~/.claude/plugins/cache/agentic-development/adev/<ver>/lib/issues/interface.mjs` — `IssueManagerInterface` (`create`/`update`/`close`/`list`/`get`/`createEpic`/`addDependency`/`walkTree`)
- `fixtures/adev-migrations-eval/dbt_project/models/` — Fixture entity set (`stg_customers/orders/products`, `order_summary`) + `stg_* → order_summary` lineage

---

## Context Packets

### Task 1 Context (Node board bridge)
- Spec: `adev-native-adapter.spec.md` (Mapping table; `STATUS_SINK_UNAVAILABLE` on un-instantiable `getIssueManager`; `BACKEND_PROJECTION_ERROR` on runtime call, code-only no raw exception/token, suffix ≤128)
- Charter: `charter.md` (Consumed APIs: `getIssueManager`/`tasks.json`; capability: adev-native adapter)
- Source files: `~/.claude/plugins/cache/.../lib/issues/registry.mjs`, `interface.mjs` (signatures only)
- Constitution: Principle 4 (credentials by name only), Principle 6 (fail visibly, named codes)

### Task 2 Context (EntityRegistrar over the board)
- Spec: `adev-native-adapter.spec.md` (Behaviors: `register_entities` upserts keyed `<entity_type>:<slug>`, no duplicate; `create_edges` links downstream→upstream; `INVALID_ENTITY_ID`)
- Charter: `charter.md` (Domain Model: EntityRecord/DependencyEdge; `<entity_type>:<slug>` cross-adapter key; Invariants: idempotent writes)
- Source files: `roles.py`, `types.py`, `errors.py` (full read); `fake.py` (register/create_edges semantics, full read); `adev_board_bridge.mjs` (Task 1)

### Task 3 Context (EntitySource over the board)
- Spec: `adev-native-adapter.spec.md` (Behavior: `list_entities()` returns one `EntityRecord` per migration issue with `upstreams` reconstructed from dependency links)
- Charter: `charter.md` (Exposed API: `EntitySource`)
- Source files: `roles.py`, `types.py` (full read); `adev_native.py` (Task 2); `adev_board_bridge.mjs` (`list`/`walkTree`)

### Task 4 Context (StatusSink over the board)
- Spec: `adev-native-adapter.spec.md` (Behaviors: `upsert_status` sets `phase`/`phase-state` idempotently; `set_blocked_reason` enumerated `{upstream-not-ready,dangling-upstream,no-driver}` else `INVALID_STATE`; `sync_edges` converges add-missing/remove-stale)
- Charter: `charter.md` (Exposed API: `StatusSink`; Invariants: idempotent writes, no churn)
- Source files: `fake.py` (upsert/blocked/sync semantics, full read); `types.py` (`PhaseState`/`BlockedReason`); `adev_native.py` (Tasks 2-3)

### Task 5 Context (named-error mapping)
- Spec: `adev-native-adapter.spec.md` (Error Cases table; the `STATUS_SINK_UNAVAILABLE` vs `BACKEND_PROJECTION_ERROR` boundary; 128-char suffix bound; review note: dropped `INVALID_REASON` → `INVALID_STATE`)
- Charter: `charter.md` (Security: credentials by name only; Observability)
- Source files: `errors.py` (full read); `adev_native.py`, `adev_board_bridge.mjs` (Tasks 1-4)

### Task 6 Context (factory wiring + conformance + fixture round-trip)
- Spec: `adev-native-adapter.spec.md` (passes the adapter-conformance suite unchanged; fixture-target: round-trip the eval entity set + `stg_* → order_summary` edges through register → list → sync_edges → list against a scratch board; re-run is a no-op)
- Charter: `charter.md` (capability: Adapter resolution; Fixture-target verification — charter-level, inherited; Testability)
- Source files: `factory.py`, `__init__.py` (modify points); `conformance.py` (`run_conformance`, reuse unchanged); `adev_native.py` (Tasks 2-5); `scratch_board.py` (Task 1 helper)
- Reference: `fixtures/adev-migrations-eval/dbt_project/models/` (entity set + lineage)

---

## Parallelization

- Group A (sequential, foundation): Task 1 (Node bridge + scratch-board helper) → Task 2 (EntityRegistrar) → Task 3 (EntitySource) → Task 4 (StatusSink) — a single chain on `adev_native.py` + the bridge.
- Group B (sequential, depends on A): Task 5 (named-error mapping — hardens `adev_native.py`/bridge) → Task 6 (factory wiring + conformance + fixture round-trip).

All tasks share `adev_native.py` / the bridge, so the plan is one dependency chain with minimal parallelism. Group B cannot start until the three roles exist (Tasks 2-4).

---

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Node board bridge + scratch-board test helper | medium | unit | — | 2 create, 0 modify |
| 2 | EntityRegistrar over the board (register_entities/create_edges) | medium | unit | Task 1 | 1 create, 2 modify |
| 3 | EntitySource over the board (list_entities) | medium | unit | Task 2 | 0 create, 1 modify |
| 4 | StatusSink over the board (upsert_status/set_blocked_reason/sync_edges) | medium | unit | Task 3 | 0 create, 1 modify |
| 5 | Named-error mapping (STATUS_SINK_UNAVAILABLE / BACKEND_PROJECTION_ERROR / INVALID_STATE / INVALID_ENTITY_ID) | small | unit | Task 4 | 0 create, 2 modify |
| 6 | Factory wiring + conformance + adev-migrations-eval fixture round-trip | medium | unit | Task 5 | 2 create, 2 modify |

---

## Task Structure

### Task 1: Node board bridge + scratch-board test helper [specialist: none]

**Charter capability:** adev-native adapter (board access seam)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/backends/adev_board_bridge.mjs`
- Create: `extensions/data-migration/engine/backends/tests/scratch_board.py`
- Test: `extensions/data-migration/engine/backends/tests/test_adev_native.py` (bridge-roundtrip + scratch-board cases; full adapter tests land in Tasks 2-5)

**Tests:** `extensions/data-migration/engine/backends/tests/test_adev_native.py`

**Context to load:**
- `adev-native-adapter.spec.md` (Mapping table; `STATUS_SINK_UNAVAILABLE` vs `BACKEND_PROJECTION_ERROR` boundary; suffix ≤128, no raw exception/token)
- `~/.claude/plugins/cache/.../lib/issues/registry.mjs`, `interface.mjs` (`getIssueManager`, manager method signatures)
- Constitution Principle 4 (credentials by name only) and 6 (named codes)

- [ ] **Write failing test** — `scratch_board.py` provisions a temp project root with `.context-index/manifest.yaml` (`tasks.backend: json`) and an empty `.context-index/tasks/tasks.json`, returns the root, and cleans up. A test invokes `adev_board_bridge.mjs` via `subprocess.run([...], shell=False)` against that scratch root for a `create-epic` then `list` op and asserts the JSON-line result round-trips; a second test points the bridge at a root with no manifest and asserts it emits `{"error":"STATUS_SINK_UNAVAILABLE"}` (non-zero exit) without leaking a stack trace.
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_adev_native.py`. Expected: FAIL — `adev_board_bridge.mjs` / `scratch_board` not found.
- [ ] **Implement** — `adev_board_bridge.mjs`: parse an op name from argv + a JSON payload from stdin, resolve the adev `lib/issues/registry.mjs` `getIssueManager(manifest, projectRoot)`; if it cannot be instantiated, print `{"error":"STATUS_SINK_UNAVAILABLE"}` and exit non-zero; dispatch ops (`create`, `update`, `list`, `get`, `create-epic`, `add-dependency`, `walk-tree`) and print one JSON line; on a runtime board error, print `{"error":"BACKEND_PROJECTION_ERROR","detail":"<≤128 chars, no stack/token>"}` and exit non-zero. No string-join shelling; stdlib/adev-lib only. Add `scratch_board.py` (tempdir context manager).
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_adev_native.py`. Expected: PASS.
- [ ] **Commit**

Branch (if not already created): `feat/task-backends/adev-native-adapter`
```bash
git add extensions/data-migration/engine/backends/adev_board_bridge.mjs extensions/data-migration/engine/backends/tests/scratch_board.py extensions/data-migration/engine/backends/tests/test_adev_native.py
git commit -m "feat(task-backends): add adev board bridge and scratch-board test helper"
```

---

### Task 2: EntityRegistrar over the board (register_entities / create_edges) [specialist: none]

**Charter capability:** adev-native adapter (EntityRegistrar role)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Create: `extensions/data-migration/engine/backends/adev_native.py`
- Modify: `extensions/data-migration/engine/backends/__init__.py:40-66` (re-export `AdevNativeBackend`)
- Modify: `extensions/data-migration/engine/backends/factory.py:24-28` (extend `BackendConfig` for `project_root`/manifest, credentials by name only)
- Test: `extensions/data-migration/engine/backends/tests/test_adev_native.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_adev_native.py`

**Context to load:**
- `adev-native-adapter.spec.md` (Behaviors: `register_entities` upserts keyed `<entity_type>:<slug>` no duplicate; `create_edges` links downstream→upstream; idempotency)
- `charter.md` (`<entity_type>:<slug>` cross-adapter key; Invariants: idempotent writes)
- `roles.py`, `types.py`, `errors.py`, `fake.py` (full read); `adev_board_bridge.mjs` (Task 1)

- [ ] **Write failing test** — against a scratch board: `AdevNativeBackend(project_root=...)` `.register_entities([EntityRecord("model:stg_orders","model"), EntityRecord("model:order_summary","model", upstreams=["model:stg_orders"])])` creates one issue per entity keyed by id and returns `RegisterResult(created=[...])`; re-running returns `created=[]`, `unchanged=[...]` with no duplicate issues on the board; `create_edges([DependencyEdge("model:order_summary","model:stg_orders")])` creates one dependency link downstream→upstream and re-running reports it in `EdgeResult.unchanged` (no duplicate link); a malformed entity id raises `INVALID_ENTITY_ID` exit 2.
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_adev_native.py`. Expected: FAIL — `AdevNativeBackend` not defined.
- [ ] **Implement** — `adev_native.py`: `AdevNativeBackend` taking project-root/manifest config; a private `_bridge(op, payload)` running `adev_board_bridge.mjs` via `subprocess.run(argv, shell=False)` and parsing the JSON line. Implement `register_entities` (validate ids via `validate_entity_id`; upsert one issue per entity keyed `<entity_type>:<slug>`, dedupe by the keyed id, populate `created`/`unchanged`) and `create_edges` (validate ids; `add-dependency` downstream→upstream, dedupe `{from,to}`, populate `created`/`unchanged`). Re-export from `__init__.py`; extend `BackendConfig`.
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_adev_native.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/adev_native.py extensions/data-migration/engine/backends/__init__.py extensions/data-migration/engine/backends/factory.py extensions/data-migration/engine/backends/tests/test_adev_native.py
git commit -m "feat(task-backends): implement EntityRegistrar over the adev board"
```

---

### Task 3: EntitySource over the board (list_entities) [specialist: none]

**Charter capability:** adev-native adapter (EntitySource role)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Modify: `extensions/data-migration/engine/backends/adev_native.py`
- Test: `extensions/data-migration/engine/backends/tests/test_adev_native.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_adev_native.py`

**Context to load:**
- `adev-native-adapter.spec.md` (Behavior: `list_entities()` returns one `EntityRecord` per migration issue with `upstreams` from the dependency links)
- `charter.md` (Exposed API: `EntitySource`)
- `roles.py`, `types.py` (full read); `adev_native.py` (Task 2); `adev_board_bridge.mjs` (`list`/`walk-tree`)

- [ ] **Write failing test** — after registering the two entities + the edge from Task 2's setup, `list_entities()` returns exactly the two `EntityRecord`s reconstructed from the board (id, `entity_type` parsed from the keyed id, `upstreams` rebuilt from the dependency links: `model:order_summary` has `upstreams == ["model:stg_orders"]`, `model:stg_orders` has `upstreams == []`). Non-migration issues on the board (if any) are excluded.
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_adev_native.py`. Expected: FAIL — `list_entities` returns nothing / upstreams unset.
- [ ] **Implement** — `list_entities`: `list` issues via the bridge, keep only migration-keyed issues (`<entity_type>:<slug>`), parse `entity_type` from the key, and reconstruct `upstreams` from each issue's dependency links (downstream→upstream). Read-only; no board mutation.
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_adev_native.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/adev_native.py extensions/data-migration/engine/backends/tests/test_adev_native.py
git commit -m "feat(task-backends): implement EntitySource list_entities over the adev board"
```

---

### Task 4: StatusSink over the board (upsert_status / set_blocked_reason / sync_edges) [specialist: none]

**Charter capability:** adev-native adapter (StatusSink role)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 3
**Files:**
- Modify: `extensions/data-migration/engine/backends/adev_native.py`
- Test: `extensions/data-migration/engine/backends/tests/test_adev_native.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_adev_native.py`

**Context to load:**
- `adev-native-adapter.spec.md` (Behaviors: `upsert_status` sets `phase:`/`phase-state:` fields idempotently; `set_blocked_reason` enumerated `{upstream-not-ready,dangling-upstream,no-driver}` → `blocked-reason:`, else `INVALID_STATE`; `sync_edges` converges add-missing/remove-stale)
- `charter.md` (Exposed API: `StatusSink`; Invariants: idempotent, no churn)
- `fake.py` (upsert/blocked/sync reference semantics, full read); `types.py` (`PhaseState`/`BlockedReason`); `adev_native.py` (Tasks 2-3)

- [ ] **Write failing test** — `upsert_status("model:stg_orders","translate","done")` sets the issue's `phase`/`phase-state` fields; an identical re-call mutates nothing (idempotent, observable via `list_entities`); a state outside `{done,blocked,in-progress}` raises `INVALID_STATE` exit 2. `set_blocked_reason("model:stg_orders","upstream-not-ready")` sets `blocked-reason`; a non-enumerated reason raises `INVALID_STATE` exit 2 (single canonical code — NOT `INVALID_REASON`). `sync_edges([e1,e3])` after `create_edges([e1,e2])` converges the board's dependency links to exactly `{e1,e3}` (e2 removed as stale, e3 added) with no duplicates.
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_adev_native.py`. Expected: FAIL — StatusSink methods not implemented.
- [ ] **Implement** — `upsert_status` (validate id + state against `PhaseState`; set `phase`/`phase-state` via the bridge `update`; no-op on unchanged values; clear `blocked-reason` when state leaves `blocked`); `set_blocked_reason` (validate id + reason against `BlockedReason`, else `INVALID_STATE`; set `blocked-reason`); `sync_edges` (compute add/remove diff of dependency links so the board converges to the argument set — add missing, remove stale, no duplicates).
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_adev_native.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/adev_native.py extensions/data-migration/engine/backends/tests/test_adev_native.py
git commit -m "feat(task-backends): implement StatusSink upsert/blocked/sync_edges over the adev board"
```

---

### Task 5: Named-error mapping [specialist: none]

**Charter capability:** adev-native adapter (fail-visibly error surface)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 4
**Files:**
- Modify: `extensions/data-migration/engine/backends/adev_native.py`
- Modify: `extensions/data-migration/engine/backends/adev_board_bridge.mjs`
- Test: `extensions/data-migration/engine/backends/tests/test_adev_native.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_adev_native.py`

**Context to load:**
- `adev-native-adapter.spec.md` (Error Cases table; `STATUS_SINK_UNAVAILABLE` (un-instantiable `getIssueManager`) vs `BACKEND_PROJECTION_ERROR:<entity-or-edge>` (runtime call), suffix ≤128, sink code only — no raw exception/token; review note: no `INVALID_REASON`)
- `charter.md` (Security: credentials by name only; Observability)
- `errors.py` (full read); `adev_native.py`, `adev_board_bridge.mjs` (Tasks 1-4)

- [ ] **Write failing test** — constructing/operating an `AdevNativeBackend` whose `getIssueManager` cannot instantiate (missing manifest / unresolvable `tasks.backend`) raises `BackendError` code `STATUS_SINK_UNAVAILABLE` exit 2; a runtime board-call failure (simulated bridge error) raises `BACKEND_PROJECTION_ERROR` with a `<entity-or-edge>` suffix truncated to ≤128 chars and NO raw stack/token in the message; `INVALID_STATE` and `INVALID_ENTITY_ID` continue to surface from the relevant role methods (regression). Add `STATUS_SINK_UNAVAILABLE` and `BACKEND_PROJECTION_ERROR` named constants to `errors.py` if absent.
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_adev_native.py`. Expected: FAIL — error codes not mapped / suffix not bounded.
- [ ] **Implement** — Map the bridge's `{"error":"STATUS_SINK_UNAVAILABLE"}` and `{"error":"BACKEND_PROJECTION_ERROR","detail":...}` JSON outcomes onto `BackendError(<code>, <suffix>)` in `_bridge`, truncating the suffix to 128 chars and stripping any raw exception text; ensure the bridge never echoes a token/cookie/bearer value (credentials by name only). Add the two named codes to `errors.py` if not already present and re-export.
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_adev_native.py`. Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/adev_native.py extensions/data-migration/engine/backends/adev_board_bridge.mjs extensions/data-migration/engine/backends/errors.py extensions/data-migration/engine/backends/tests/test_adev_native.py
git commit -m "feat(task-backends): map adev-native board failures to named error codes"
```

---

### Task 6: Factory wiring + conformance + adev-migrations-eval fixture round-trip [specialist: none]

**Charter capability:** Adapter resolution + Adapter-conformance suite (fixture-target verification)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 5
**Files:**
- Modify: `extensions/data-migration/engine/backends/factory.py:43-47` (wire real `adev-native` adapter)
- Modify: `extensions/data-migration/engine/backends/__init__.py` (ensure `AdevNativeBackend` exported)
- Create: `extensions/data-migration/engine/backends/tests/test_conformance_adev_native.py`
- Create: _(extends)_ the fixture-target case within `test_conformance_adev_native.py`
- Test: `extensions/data-migration/engine/backends/tests/test_conformance_adev_native.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_conformance_adev_native.py`

**Context to load:**
- `adev-native-adapter.spec.md` (passes `run_conformance` unchanged; fixture-target: round-trip the eval entity set + `stg_* → order_summary` edges through register → list → sync_edges → list; re-run is a no-op)
- `charter.md` (Adapter resolution; Fixture-target verification — charter-level, inherited; Testability)
- `factory.py`, `__init__.py` (modify points); `conformance.py` (`run_conformance`, reuse unchanged); `adev_native.py` (Tasks 2-5); `scratch_board.py` (Task 1)
- Reference: `fixtures/adev-migrations-eval/dbt_project/models/` (`stg_customers/orders/products`, `order_summary`; `stg_* → order_summary` lineage)

- [ ] **Write failing test** — (a) `resolve_backend({"backend":"adev-native","project_root":<scratch>})` returns an `AdevNativeBackend` satisfying the `BackendAdapter` protocol (no `NotImplementedError`, no `UNKNOWN_BACKEND`); (b) `test_conformance_adev_native.py` calls `run_conformance(make_adapter)` where `make_adapter` returns a fresh `AdevNativeBackend` over a fresh scratch board — all generic contracts pass unchanged; (c) the charter fixture-target: register the eval entities (`model:stg_customers`, `model:stg_orders`, `model:stg_products`, `model:order_summary`) and the three `stg_* → order_summary` `DependencyEdge`s, then assert `list_entities()` returns the four entities with their `upstreams[]`, the dependency links equal the three edges, `sync_edges` with a reduced set converges, and a full re-run (register → create_edges → sync_edges) is a no-op (no duplicate issues/links).
- [ ] **Verify test fails** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_conformance_adev_native.py`. Expected: FAIL — factory still deferred (`NotImplementedError`) / conformance not wired.
- [ ] **Implement** — In `factory.py`, replace the deferred `adev-native` entry with `lambda config: AdevNativeBackend(...)` (reading `project_root`/manifest from config). Ensure `__init__.py` exports `AdevNativeBackend`. Add `test_conformance_adev_native.py` wiring `run_conformance` (reused unchanged) to a scratch-board factory, plus the fixture round-trip + re-run-no-op case (reuse the fixture entity/edge constants from the backend-interfaces fixture test where possible).
- [ ] **Verify test passes** — Run `pytest -q extensions/data-migration/engine/backends/tests/test_conformance_adev_native.py`. Expected: PASS. Then run the full backend suite: `pytest -q extensions/data-migration/engine/backends/` — all green.
- [ ] **Commit**
```bash
git add extensions/data-migration/engine/backends/factory.py extensions/data-migration/engine/backends/__init__.py extensions/data-migration/engine/backends/tests/test_conformance_adev_native.py
git commit -m "feat(task-backends): wire adev-native into the factory and pass conformance + eval fixture round-trip"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (full suite green, including `extensions/data-migration/engine/backends/` and the new adev-native conformance run)
- Lint passes: `ruff check .`
- Type/contract check: the three role `Protocol`s satisfied by `AdevNativeBackend` (asserted via `runtime_checkable` in the conformance suite; no separate typecheck command configured)
- All acceptance criteria from `adev-native-adapter.spec.md` satisfied, including: passes `run_conformance` unchanged, the four named-error paths, and the charter-mandated `adev-migrations-eval` fixture round-trip with a no-op re-run (Task 6)
- Tests touch only a scratch/temp board, never a real project board

> No `governance/gates.yaml` present — using constitution Quality Gates (`pytest -q`, `ruff check .`).
