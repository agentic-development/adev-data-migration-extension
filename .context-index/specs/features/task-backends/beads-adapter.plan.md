<!-- partial_schema: plan@1 -->

# Implementation Plan: beads Adapter

> **Methodology:** adev
> **Charter:** .context-index/specs/features/task-backends/charter.md
> **Spec:** .context-index/specs/features/task-backends/beads-adapter.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-03)
> **Platform:** Python 3.11+, stdlib-first (subprocess, no heavy deps); pytest

**Goal:** Implement a `BeadsBackend` adapter that satisfies the three backend roles (`EntitySource`, `StatusSink`, `EntityRegistrar`) over the beads (`br`) CLI, and passes the shared adapter-conformance suite plus the `adev-migrations-eval` fixture round-trip.

**Architecture:** Mirror the sibling `AdevNativeBackend` shape: a thin, injectable `br` invoker seam (`subprocess.run(argv, shell=False)` — no string-join) maps `EntityRecord`s to beads epics (title `<entity_type>:<slug>` + `entity-type:` label), `phase_status`/`state`/`blocked_reason` to `phase:`/`phase-state:`/`blocked-reason:` labels, and `DependencyEdge`s to `br dep` relations (downstream→upstream). All ids and label values are validated *before* entering the argv array to block flag-injection even under `shell=False`. `br` is an optional dependency: a missing `br` at runtime surfaces `STATUS_SINK_UNAVAILABLE` (exit 2), never a silent skip. The review note (reuse `engine/backends/conformance.py`, guard live-`br` tests with `skipif`) is honored throughout — the adapter is driven by an injected fake invoker so the suite needs no real `br` in CI.

---

## Review Notes Addressed

The review verdict was **PASS_WITH_NOTES**. The notes are carried into the plan:
- **Reuse the shared conformance suite** (`engine/backends/conformance.py`) exactly as the adev-native sibling does — Task 5 imports `run_conformance` and runs it unchanged against a `BeadsBackend` built over a fake invoker.
- **`br` is an optional external CLI — guard tests with `skipif` when `br` is absent.** The conformance + fixture tests run against an *injected fake invoker* (no real `br` needed, never skipped). A separate, optional smoke test that shells the real `br` is `skipif(shutil.which("br") is None)`.

---

## File Structure

**Create:**
- `extensions/data-migration/engine/backends/beads.py` — `BeadsBackend` adapter + the injectable `BrInvoker` seam (default real-`br` invoker + named-error mapping).
- `extensions/data-migration/engine/backends/tests/fake_br.py` — in-memory fake `br` invoker (epics + labels + dep graph) the tests inject; mirrors the role of `scratch_board.py` for adev-native.
- `extensions/data-migration/engine/backends/tests/test_beads.py` — unit tests for the `br` wrapper, mapping, validation/flag-injection guard, and runtime-unavailable behavior.
- `extensions/data-migration/engine/backends/tests/test_conformance_beads.py` — shared `run_conformance` suite + `adev-migrations-eval` fixture round-trip against the fake invoker, plus an optional real-`br` smoke test (`skipif`).

**Modify:**
- `extensions/data-migration/engine/backends/factory.py:69-73` — replace the `"beads": _deferred("beads")` registry slot with a real `_make_beads` constructor.
- `extensions/data-migration/engine/backends/__init__.py:15,43-72` — re-export `BeadsBackend` (and add to `__all__`).

**Reference (read, do not modify):**
- `extensions/data-migration/engine/backends/adev_native.py` — the sibling adapter; follow its bridge-seam, dedupe, idempotency, and error-mapping patterns.
- `extensions/data-migration/engine/backends/conformance.py` — the shared suite; import `run_conformance` unchanged.
- `extensions/data-migration/engine/backends/roles.py` — the three Protocols + `RegisterResult`/`EdgeResult` shapes the adapter must return.
- `extensions/data-migration/engine/backends/types.py` — `EntityRecord`/`DependencyEdge`, `PhaseState`/`BlockedReason` enums, `validate_entity_id`.
- `extensions/data-migration/engine/backends/errors.py` — named codes (`STATUS_SINK_UNAVAILABLE`, `BACKEND_PROJECTION_ERROR`, `INVALID_STATE`, `INVALID_ENTITY_ID`).
- `extensions/data-migration/engine/backends/tests/test_conformance_adev_native.py` — the conformance+fixture test shape to mirror.
- `extensions/data-migration/engine/backends/tests/scratch_board.py` — the test-fixture/skip-guard pattern to mirror in `fake_br.py`.

## Context Packets

### Task 1 Context (`br` invoker seam)
- Spec: `beads-adapter.spec.md` (criteria 1, 7; Behaviors "br not on PATH", "br invocation fails"; Error Cases table)
- Charter: `charter.md` (capability: beads adapter; Quality: Security — credentials by name only)
- Source files: `adev_native.py:89-143` (the `_bridge`/`_raise_bridge_error` seam — follow this shape), `errors.py` (full)
- Constitution: Principles 4 (credentials by name), 6 (fail visibly)

### Task 2 Context (EntitySource over beads)
- Spec: `beads-adapter.spec.md` (criterion 4; Behavior "list_entities"; Mapping table)
- Source files: `adev_native.py:217-260` (`list_entities` reconstruction), `types.py` (`EntityRecord`)
- Reference: `fake_br.py` (Task 1 output — epic+label+dep query surface)

### Task 3 Context (StatusSink over beads)
- Spec: `beads-adapter.spec.md` (criteria 3, 5; Behaviors "sync_edges convergence", "upsert_status", "set_blocked_reason")
- Source files: `adev_native.py:329-413` (`upsert_status`/`set_blocked_reason`/`sync_edges` — idempotency + convergence), `types.py` (`PhaseState`/`BlockedReason`)

### Task 4 Context (EntityRegistrar over beads)
- Spec: `beads-adapter.spec.md` (criteria 2, 3, 8; Behaviors "register_entities", "create_edges")
- Source files: `adev_native.py:262-327` (`register_entities`/`create_edges` dedupe + label/argv validation), `types.py` (`validate_entity_id`)

### Task 5 Context (Conformance + fixture round-trip)
- Spec: `beads-adapter.spec.md` (criteria 6, 9, 10; the fixture-target acceptance check)
- Charter: `charter.md` (Quality Attributes: Fixture-target verification — non-negotiable)
- Source files: `conformance.py` (`run_conformance`, import unchanged), `test_conformance_adev_native.py` (full — mirror its `_EVAL_ENTITIES`/`_EVAL_EDGES` + round-trip)
- Reference: `factory.py:69-73,76-87` (`resolve_backend` registry slot to wire)

## Parallelization

- Group A (sequential): Task 1 → Task 4 → Task 3 → Task 2 (all share `beads.py`)
- Group B (sequential, after A): Task 5 (shares `factory.py`/`__init__.py`/`beads.py`; depends on all roles existing)

All tasks touch `beads.py`, so the plan is effectively sequential. Task 1 (the invoker seam + fake) is the foundation every later task builds on.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | `br` invoker seam + fake invoker | small | unit | — | 2 create, 0 modify |
| 2 | EntitySource over beads (`list_entities`) | medium | unit | Task 1, Task 4 | 0 create, 1 modify |
| 3 | StatusSink over beads (status/reason/edges) | medium | unit | Task 1, Task 4 | 0 create, 1 modify |
| 4 | EntityRegistrar over beads (register/edges) | medium | unit | Task 1 | 0 create, 1 modify |
| 5 | Conformance + fixture round-trip + factory wiring | medium | unit | Tasks 1-4 | 2 create, 2 modify |

All tasks resolve to the `unit` strategy (source: fallback) and inject a fake `br` invoker — no external infrastructure is required for the suite. (The single optional real-`br` smoke test in Task 5 is `skipif`-guarded and excluded from the default run.) No `## Test Infrastructure Requirements` section is emitted: the spec declares no `infra_requirements:` and every task is unit-tested against the fake invoker.

## Task Structure

> Per-task `- [ ]` checkboxes are authoring guides only; authoritative task state lives in the spec's lifecycle log. All commands use the constitution quality gates: `pytest -q` and `ruff check .`.

### Task 1: `br` invoker seam + fake invoker [specialist: none]

**Charter capability:** beads adapter (the injectable invocation seam — Quality: Testability, Security)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/backends/beads.py` (the `BrInvoker` seam + the `BeadsBackend` skeleton ctor that takes an injected invoker)
- Create: `extensions/data-migration/engine/backends/tests/fake_br.py` (in-memory fake `br`: epics keyed by title, label sets per epic, dep edges)
- Test: `extensions/data-migration/engine/backends/tests/test_beads.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_beads.py`

**Context to load:**
- `adev_native.py:89-143` (the `_bridge`/`_raise_bridge_error` seam to mirror)
- `errors.py` (the named codes + `BackendError`)

- [ ] **Write failing test**

In `test_beads.py`: assert the default `BrInvoker` builds an argv list and calls `subprocess.run(argv, shell=False)` (monkeypatch `subprocess.run`, assert `shell=False` and that argv is a `list`, never a joined string); assert a missing `br` (FileNotFoundError from the invoker) maps to `BackendError(STATUS_SINK_UNAVAILABLE)` exit 2; assert a non-zero `br` exit maps to `BackendError(BACKEND_PROJECTION_ERROR, <detail>)` with the detail collapsed to one line and bounded to 128 chars (no raw stdout/token leak). Also exercise the `fake_br` invoker directly: `epic add`/`label add`/`dep add` mutate its in-memory state and a `list`-style query reflects them.

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/backends/tests/test_beads.py`
Expected: FAIL — `No module named '...beads'` / `BeadsBackend is not defined`.

- [ ] **Implement**

In `beads.py`: define a `BrInvoker` Protocol/callable seam `(argv: list[str]) -> CompletedProcess`-like result. Provide a default `subprocess`-backed invoker (`subprocess.run(["br", *argv], shell=False, capture_output=True, text=True)`); map `FileNotFoundError` → `STATUS_SINK_UNAVAILABLE`, non-zero return → `BACKEND_PROJECTION_ERROR` with `" ".join(detail.split())[:128]` (br exit code/argv tag only, never raw output). Add a `BeadsBackend.__init__(self, *, invoker=None)` that defaults to the real invoker but accepts an injected fake. In `fake_br.py`: an in-memory invoker that interprets `epic add`, `label add/remove`, `dep add/remove`, and list/query subcommands against dicts (epics by title, label sets, dep pairs), returning structured output the adapter parses.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/backends/tests/test_beads.py`
Expected: PASS

- [ ] **Commit**

Branch (if not already created): `feat/task-backends/beads-adapter`

```bash
git add extensions/data-migration/engine/backends/beads.py extensions/data-migration/engine/backends/tests/fake_br.py extensions/data-migration/engine/backends/tests/test_beads.py
git commit -m "feat(task-backends): add br invoker seam + fake invoker for beads adapter"
```

### Task 4: EntityRegistrar over beads (register_entities / create_edges) [specialist: none]

**Depends on:** Task 1
**Charter capability:** beads adapter (scaffolding write side; Idempotent writes)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/backends/beads.py` (add `register_entities`, `create_edges`)
- Test: `extensions/data-migration/engine/backends/tests/test_beads.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_beads.py`

**Context to load:**
- `adev_native.py:262-327` (`register_entities`/`create_edges` dedupe + index pattern)
- `types.py` (`validate_entity_id`, `DependencyEdge`)

- [ ] **Write failing test**

Assert `register_entities` creates one epic per entity (title `<entity_type>:<slug>` + `entity-type:<type>` label) via the fake invoker; a re-run dedupes by title+label (`created == []`, `unchanged == [ids]`, no duplicate epic). Assert `create_edges` issues `br dep add <from> <to>` downstream→upstream, dedupes (second call → `unchanged`), and returns `EdgeResult`. **Flag-injection guard:** assert that an entity id beginning with `--` (e.g. `model:--oops` is already rejected by the grammar, but test a raw `"--flag"` id and an upstream id with a leading dash) raises `INVALID_ENTITY_ID` *before* any argv reaches the invoker (the fake records zero calls).

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/backends/tests/test_beads.py`
Expected: FAIL — `BeadsBackend has no attribute 'register_entities'`.

- [ ] **Implement**

Add `register_entities`/`create_edges` to `BeadsBackend`. Validate every id and upstream via `validate_entity_id` up front (no unvalidated string reaches the argv array; label values restricted to the enumerated sets). Build an epic index from a `br` list query; create absent epics with `epic add` + `entity-type:` label; dedupe present ones. For edges, `br dep add <from-id> <to-id>` with local reflection so an in-batch repeat dedupes. Return `RegisterResult`/`EdgeResult` exactly like the sibling.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/backends/tests/test_beads.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backends/beads.py extensions/data-migration/engine/backends/tests/test_beads.py
git commit -m "feat(task-backends): implement EntityRegistrar over beads (epics + br dep)"
```

### Task 3: StatusSink over beads (upsert_status / set_blocked_reason / sync_edges) [specialist: none]

**Depends on:** Task 1, Task 4
**Charter capability:** beads adapter (projection side; Idempotent writes — converge edges)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/backends/beads.py` (add `upsert_status`, `set_blocked_reason`, `sync_edges`)
- Test: `extensions/data-migration/engine/backends/tests/test_beads.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_beads.py`

**Context to load:**
- `adev_native.py:329-413` (status/reason/sync_edges idempotency + convergence)
- `types.py` (`PhaseState`, `BlockedReason`)

- [ ] **Write failing test**

Assert `upsert_status(id, phase, state)` sets `phase:<P>`/`phase-state:<S>` labels (old `phase:`/`phase-state:` labels replaced, not accumulated); an unchanged re-call mutates nothing (fake records no label op). Assert a state outside `PhaseState` raises `INVALID_STATE` exit 2. Assert `set_blocked_reason(id, reason)` sets `blocked-reason:<C>` for an enumerated code and raises `INVALID_STATE` for a non-enumerated reason; leaving the `blocked` state clears a stale `blocked-reason:` label. Assert `sync_edges` converges the `br dep` set (adds missing, removes stale, no duplicates) and a re-sync to the same set is a no-op.

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/backends/tests/test_beads.py`
Expected: FAIL — `BeadsBackend has no attribute 'upsert_status'`.

- [ ] **Implement**

Add the three `StatusSink` methods. Validate id + state/reason against the enums before any label op (label values restricted to the enumerated sets — no unvalidated string in argv). Replace prior `phase:`/`phase-state:` labels on upsert; clear `blocked-reason:` when state leaves `blocked`; no-op when the target label set already matches. `sync_edges`: group wanted upstreams per downstream, diff against the current `br dep` graph, `dep add` missing / `dep remove` stale; skip when already converged.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/backends/tests/test_beads.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backends/beads.py extensions/data-migration/engine/backends/tests/test_beads.py
git commit -m "feat(task-backends): implement StatusSink over beads (labels + br dep convergence)"
```

### Task 2: EntitySource over beads (list_entities) [specialist: none]

**Depends on:** Task 1, Task 4
**Charter capability:** beads adapter (read side)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/backends/beads.py` (add `list_entities`)
- Test: `extensions/data-migration/engine/backends/tests/test_beads.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_beads.py`

**Context to load:**
- `adev_native.py:217-260` (`list_entities` reconstruction from board + deps)
- `types.py` (`EntityRecord`)

- [ ] **Write failing test**

After registering entities + edges through the fake invoker, assert `list_entities()` returns one `EntityRecord` per migration epic: `id` = the title key, `entity_type` parsed from the key, `upstreams` rebuilt from the `br dep` graph, and `phase_status`/`state`/`blocked_reason` reconstructed from the `phase:`/`phase-state:`/`blocked-reason:` labels. Assert non-migration epics (titles without a `<type>:<slug>` key) are excluded.

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/backends/tests/test_beads.py`
Expected: FAIL — `BeadsBackend has no attribute 'list_entities'`.

- [ ] **Implement**

Add `list_entities` (read-only). Query epics + labels + the `br dep` graph from the invoker; build a board-id→title map for migration-keyed epics; reconstruct each `EntityRecord` with `upstreams` mapped back to keyed titles and the projection fields parsed from labels. Exclude non-keyed epics.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/backends/tests/test_beads.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backends/beads.py extensions/data-migration/engine/backends/tests/test_beads.py
git commit -m "feat(task-backends): implement EntitySource over beads (epics + br dep graph)"
```

### Task 5: Conformance + fixture round-trip + factory wiring [specialist: none]

**Depends on:** Task 1, Task 2, Task 3, Task 4
**Charter capability:** beads adapter, Adapter resolution, Adapter-conformance suite (Quality: Fixture-target verification — non-negotiable)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/backends/tests/test_conformance_beads.py`
- Modify: `extensions/data-migration/engine/backends/factory.py:69-73` (real `_make_beads`; drop the deferred slot)
- Modify: `extensions/data-migration/engine/backends/__init__.py:15,43-72` (re-export `BeadsBackend` + `__all__`)
- Test: `extensions/data-migration/engine/backends/tests/test_conformance_beads.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_conformance_beads.py`

**Context to load:**
- `conformance.py` (`run_conformance` — import unchanged)
- `test_conformance_adev_native.py` (full — mirror `_EVAL_ENTITIES`/`_EVAL_EDGES` + round-trip shape)
- `factory.py:69-87` (registry slot + `resolve_backend`)

- [ ] **Write failing test**

In `test_conformance_beads.py`: import `run_conformance` from the shared suite and run it unchanged against `make_adapter = lambda: BeadsBackend(invoker=FakeBr())` (each call a fresh fake → isolated state). Add the `adev-migrations-eval` fixture-target test (mirroring the adev-native one): register `stg_customers/stg_orders/stg_products/order_summary`, `create_edges` the three `stg_* → order_summary` edges, assert `list_entities` reconstructs the upstreams, `sync_edges` to a reduced set converges, and a full re-run is a no-op (no duplicate epics, no duplicate deps). Add `test_factory_resolves_real_beads_adapter` asserting `resolve_backend({"backend":"beads", ...})` returns a `BeadsBackend` (not `NotImplementedError`). Add `test_eval_fixture_entities_exist_on_disk` guarding the four fixture `.sql` models exist. Add one **optional** real-`br` smoke test guarded by `@pytest.mark.skipif(shutil.which("br") is None, reason="br not installed")`.

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/backends/tests/test_conformance_beads.py`
Expected: FAIL — `cannot import name 'BeadsBackend'` / factory still raises `NotImplementedError` for `beads`.

- [ ] **Implement**

Replace `factory.py`'s `"beads": _deferred("beads")` with a `_make_beads(config)` constructor (reads any beads connection settings by env-var NAME only; default real invoker). Re-export `BeadsBackend` from `__init__.py` and add it to `__all__`. Ensure the fixture test reads the four models via the same `parents[5]/fixtures/adev-migrations-eval/...` path the sibling uses.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/backends/tests/test_conformance_beads.py`
Expected: PASS (the real-`br` smoke test skips when `br` is absent)

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backends/tests/test_conformance_beads.py extensions/data-migration/engine/backends/factory.py extensions/data-migration/engine/backends/__init__.py
git commit -m "feat(task-backends): wire beads adapter into factory + pass shared conformance and eval fixture"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q`
- Lint passes: `ruff check .`
- All acceptance criteria from the spec satisfied:
  - Three roles implemented over `br` (`shell=False` argv) — Tasks 1-4
  - `register_entities` dedupe by title+label — Task 4
  - `create_edges`/`sync_edges` converge `br dep` downstream→upstream — Tasks 3, 4
  - `list_entities` reconstructs from epics + `br dep` — Task 2
  - `upsert_status`/`set_blocked_reason` idempotent label writes — Task 3
  - Shared adapter-conformance suite passes unchanged — Task 5
  - Injectable invoker; missing `br` → `STATUS_SINK_UNAVAILABLE` exit 2 — Tasks 1, 5
  - Ids + label values validated before argv insertion (flag-injection blocked) — Tasks 1, 4
  - Fixture-target round-trip on `adev-migrations-eval` — Task 5
  - No constitutional violations (credentials by name; no AI-attribution trailers)
