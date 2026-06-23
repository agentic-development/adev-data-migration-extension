<!-- partial_schema: plan@1 -->

# Implementation Plan: Engine reads topology from the inventory store

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-engine/charter.md
> **Spec:** .context-index/specs/features/migration-engine/engine-reads-inventory-store.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-23)
> **Platform:** Python 3.11+ (stdlib-first), pytest

**Goal:** Source the engine's entity set + declared upstreams from the inventory store (via a new store-backed `EntitySource`) instead of the task backend, demoting the task backend to a projection sink.

**Architecture:** A new `InventoryStoreSource` (in `engine/inventory/source.py`) implements the existing `backends.roles.EntitySource` protocol, wrapping `InventoryStore.read()` and mapping each `StoreRecord` → `backends.EntityRecord`. The topology-reading CLIs (`phase_ready`, `phase_blocked`, `project_status`) gain a `--store-dir` flag (default `inventory/`) and construct an `InventoryStoreSource` as their default topology source, while keeping the injectable-source seam for tests. `backend_projection` is realigned so its *desired* set reads from the store and its *current* view still reads from the task backend (two sources). The core graph/frontier algorithms (`derive_edges`/`detect_cycle`/`compute_ready`/`compute_blocked`) are byte-for-byte unchanged — only source wiring changes. Because all store access routes through the `InventoryStore` API (never opening `inventory.db`/`inventory.jsonl` directly), the access-surface guard stays green with no `_ALLOWLIST` change.

**Review note on `phase_backlog` (deliberate scope correction):** The review notes and spec list `phase_backlog` among the CLIs to switch. Inspection of `phase_backlog.py` shows it does NOT read a topology source at all — it takes a single `--entity` and reads only the lifecycle log + phase contract (`dg.compute_backlog`, no `load_entities`). There is no entity-source to switch. The plan therefore does NOT add `--store-dir` to `phase_backlog` (doing so would add a dead, misleading flag). This is recorded here per the skill's "disagreements are advisory" guidance; the spec's true intent ("CLIs that read topology") is satisfied by `phase_ready`/`phase_blocked`/`project_status`.

---

## File Structure

**Create:**
- `extensions/data-migration/engine/inventory/source.py` — `InventoryStoreSource` (EntitySource impl) wrapping `InventoryStore.read()`, mapping `StoreRecord` → `backends.EntityRecord`.
- `extensions/data-migration/engine/tests/test_inventory_source.py` — unit tests for `InventoryStoreSource` (protocol satisfaction, record mapping, empty/absent store, store-fault propagation).
- `extensions/data-migration/engine/tests/test_store_topology_fixture_target.py` — fixture-target test: frontier/projection over `adev-migrations-eval` entities read from a seeded inventory store.

**Modify:**
- `extensions/data-migration/engine/phase_ready.py` — add `--store-dir` flag; default source is an `InventoryStoreSource`; keep injectable-source seam.
- `extensions/data-migration/engine/phase_blocked.py` — same `--store-dir` switch.
- `extensions/data-migration/engine/project_status.py` — split topology source (store) from projection sink (backend); add `--store-dir`.
- `extensions/data-migration/engine/backend_projection.py` — split single `source` param into `desired_source` (store) + `current_source` (backend) across `project()` and the derive/current helpers.
- `extensions/data-migration/engine/tests/test_backend_projection.py` — update for the two-source signature.
- `extensions/data-migration/engine/tests/test_project_status_cli.py` — update for store-backed desired source + `--store-dir`.
- `extensions/data-migration/engine/tests/test_phase_ready.py` — update for store-backed default + injected-source seam.
- `extensions/data-migration/engine/tests/test_phase_blocked.py` — update for store-backed default + injected-source seam.

**Reference (read, do not modify):**
- `extensions/data-migration/engine/backends/roles.py` — the `EntitySource` protocol the new source satisfies.
- `extensions/data-migration/engine/backends/types.py` — `EntityRecord` shape to map onto.
- `extensions/data-migration/engine/inventory/store.py` — `InventoryStore.read()` API and `StoreError` faults.
- `extensions/data-migration/engine/inventory/record.py` — `StoreRecord` shape to map from.
- `extensions/data-migration/engine/dependency_graph.py` — `load_entities`/`compute_*` (UNCHANGED — consumes the protocol).
- `extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py` — the guard that must stay green (no `_ALLOWLIST` change).
- `extensions/data-migration/engine/tests/test_frontier_fixture_target.py` — pattern for the new fixture-target test.

## Context Packets

### Task 1 Context (InventoryStoreSource)
- Spec: `engine-reads-inventory-store.spec.md` (criteria 1, 4, 5, 6; Behaviors 1, 2, 5)
- Charter: `migration-engine/charter.md` (capability: "Engine reads topology from the inventory store")
- Source: `engine/backends/roles.py` (full — `EntitySource` protocol), `engine/backends/types.py` (`EntityRecord`), `engine/inventory/store.py` (`InventoryStore.read()`, `StoreError`), `engine/inventory/record.py` (`StoreRecord`)
- Constitution: Principles 2, 3, 6; Single-writer / access-surface

### Task 2 Context (backend_projection two sources)
- Spec: criterion 3; Behavior 3
- Source: `engine/backend_projection.py` (full), `engine/dependency_graph.py` (signatures only — UNCHANGED)
- Sibling: Task 1's `InventoryStoreSource`

### Task 3 Context (switch read CLIs)
- Spec: criterion 2; Behaviors 1, 4, 6
- Source: `engine/phase_ready.py`, `engine/phase_blocked.py` (full), Task 1's source
- Sample/pattern: existing `--backend` flag + `_resolve_source` seam in `phase_ready.py`

### Task 4 Context (switch project_status CLI)
- Spec: criterion 3
- Source: `engine/project_status.py` (full), Task 2's two-source `project()`

### Task 5 Context (fixture-target)
- Spec: criterion 7; charter Fixture-target quality attribute (non-negotiable)
- Source: `engine/tests/test_frontier_fixture_target.py` (pattern), `fixtures/adev-migrations-eval`, Task 1's source, `engine/inventory/store.py` (seed via `InventoryStore.write()`)

## Parallelization

- Group A (sequential): Task 1 → Task 3 → Task 4 (Task 3/4 depend on Task 1's source)
- Group B (sequential): Task 1 → Task 2 → Task 4 (Task 4's project_status uses Task 2's two-source project)
- Group C (independent after Task 1+contract): Task 5 (fixture-target) — depends on Tasks 1-4 wiring

Task 1 is the foundation for all others. Tasks 2 and 3 can proceed in parallel once Task 1 lands; Task 4 joins them; Task 5 runs last as the integration check.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | `InventoryStoreSource` (EntitySource impl) | medium | unit | — | 2 create, 0 modify |
| 2 | Split `backend_projection` into desired_source + current_source | medium | unit | Task 1 | 0 create, 2 modify |
| 3 | Switch `phase_ready` / `phase_blocked` to the store source (`--store-dir`) | medium | unit | Task 1 | 0 create, 4 modify |
| 4 | Switch `project_status` to store-desired + backend-current (`--store-dir`) | medium | unit | Task 1, Task 2 | 0 create, 2 modify |
| 5 | Fixture-target: frontier/projection over `adev-migrations-eval` store | medium | unit | Task 1, 2, 3, 4 | 1 create, 0 modify |

All tasks resolve to the `unit` strategy (source: fallback) — pure functions over (store + contract + lifecycle log), no external infrastructure. The `adev-migrations-eval` fixture is a committed submodule, not an external system, so no Test Infrastructure Requirements section is emitted.

## Task Structure

### Task 1: `InventoryStoreSource` (EntitySource impl) [specialist: none]

**Charter capability:** Engine reads topology from the inventory store
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/inventory/source.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_source.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_source.py`

**Context to load:**
- `engine/backends/roles.py` (the `EntitySource` protocol — `list_entities() -> List[EntityRecord]`)
- `engine/backends/types.py` (`EntityRecord` fields: `id`, `entity_type`, `upstreams`, `metadata`)
- `engine/inventory/store.py` (`InventoryStore(project_root, store_dir).read() -> List[StoreRecord]`; raises `StoreError` on `PATH_ESCAPE`/malformed)
- `engine/inventory/record.py` (`StoreRecord` fields: `id`, `entity_type`, `upstreams`, `metadata`)

**Design:** `InventoryStoreSource.__init__(self, project_root, store_dir="inventory")` constructs an `InventoryStore` internally (routes ALL store access through the `InventoryStore` API — never opens `inventory.db`/`inventory.jsonl`, so the access-surface guard stays green and the file is NOT added to `_ALLOWLIST`). `list_entities()` calls `store.read()` and maps each `StoreRecord` → `EntityRecord(id=..., entity_type=..., upstreams=list(...), metadata=dict(...))`. An empty/absent store → `store.read()` returns `[]` → `list_entities()` returns `[]`. Store faults (`StoreError`) propagate out of `list_entities()` so the engine's existing `dependency_graph.load_entities` wrapper maps them to `ENTITY_SOURCE_UNAVAILABLE` (exit 2) — do NOT catch+swallow inside the source.

- [ ] **Write failing test**

```python
import inventory.source as src_mod
from inventory.source import InventoryStoreSource
from inventory.store import InventoryStore
from inventory.record import StoreRecord
from backends.roles import EntitySource
from backends.types import EntityRecord

def test_satisfies_entity_source_protocol(tmp_path):
    s = InventoryStoreSource(project_root=tmp_path, store_dir="inventory")
    assert isinstance(s, EntitySource)

def test_maps_store_record_to_entity_record(tmp_path):
    InventoryStore(tmp_path, "inventory").write([
        StoreRecord(id="t:a", entity_type="t", upstreams=[], metadata={}),
        StoreRecord(id="t:b", entity_type="t", upstreams=["t:a"], metadata={"k": "v"}),
    ])
    out = {e.id: e for e in InventoryStoreSource(tmp_path, "inventory").list_entities()}
    assert out["t:b"].entity_type == "t"
    assert out["t:b"].upstreams == ["t:a"]
    assert out["t:b"].metadata == {"k": "v"}
    assert isinstance(out["t:b"], EntityRecord)

def test_empty_store_returns_empty(tmp_path):
    assert InventoryStoreSource(tmp_path, "inventory").list_entities() == []

def test_store_fault_propagates(tmp_path):
    # path escape raises StoreError out of list_entities (engine wraps -> ENTITY_SOURCE_UNAVAILABLE)
    import pytest
    from inventory.errors import StoreError
    with pytest.raises(StoreError):
        InventoryStoreSource(tmp_path, "../escape").list_entities()
```

- [ ] **Verify test fails**

Run: `cd extensions/data-migration/engine && python -m pytest tests/test_inventory_source.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'inventory.source'`

- [ ] **Implement**

Create `inventory/source.py` with `InventoryStoreSource` per the Design block. Construct the `InventoryStore` in `__init__` (so path-escape on a bad `store_dir` surfaces as `StoreError` on first read), map records in `list_entities()`.

- [ ] **Verify test passes**

Run: `cd extensions/data-migration/engine && python -m pytest tests/test_inventory_source.py tests/test_inventory_access_surface_guard.py -q`
Expected: PASS (including the access-surface guard staying green)

- [ ] **Commit**

Branch (if not already created): `feat/migration-engine/inventory-store-source`

```bash
git add extensions/data-migration/engine/inventory/source.py extensions/data-migration/engine/tests/test_inventory_source.py
git commit -m "feat(migration-engine): add InventoryStoreSource EntitySource over InventoryStore.read"
```

---

### Task 2: Split `backend_projection` into desired_source + current_source [specialist: none]

**Charter capability:** Engine reads topology from the inventory store
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Modify: `extensions/data-migration/engine/backend_projection.py`
- Test: `extensions/data-migration/engine/tests/test_backend_projection.py`

**Tests:** `extensions/data-migration/engine/tests/test_backend_projection.py`

**Context to load:**
- `engine/backend_projection.py` (full — `project`, `derive_desired_status`, `derive_desired_edges`, `_current_status`, `_current_edges`)
- Task 1's `InventoryStoreSource`

**Design:** Replace the single `source` parameter in `project()` with `desired_source` (store) + `current_source` (backend). `derive_desired_status` / `derive_desired_edges` consume `desired_source`; `_current_status` / `_current_edges` consume `current_source`. CRITICAL: do NOT point both at the same source — the idempotency diff must compare store-truth (desired) against backend-present-state (current). The `StatusSink` write path is unchanged. Core `dg.*` calls are unchanged.

- [ ] **Write failing test**

```python
def test_project_uses_two_distinct_sources(...):
    # desired derived from a store-backed source; current read from the backend sink
    # second run with no lifecycle change issues zero mutations (idempotent)
    summary = bp.project(contract, store_source, backend, root, log_dir,
                         gate_phase, probe=probe)  # desired_source=store, current_source=backend
    ...
```

(Update existing tests to the new keyword/positional signature: `project(contract, desired_source, current_source, sink, ...)` — keep one test asserting desired comes from the store and current from the backend, and the zero-mutation idempotent re-run.)

- [ ] **Verify test fails**

Run: `cd extensions/data-migration/engine && python -m pytest tests/test_backend_projection.py -q`
Expected: FAIL — signature mismatch (`project()` got unexpected/missing source args)

- [ ] **Implement**

Refactor `backend_projection.py`: thread `desired_source` through `derive_desired_*`, `current_source` through `_current_*`. Update `project()` signature and its internal calls.

- [ ] **Verify test passes**

Run: `cd extensions/data-migration/engine && python -m pytest tests/test_backend_projection.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backend_projection.py extensions/data-migration/engine/tests/test_backend_projection.py
git commit -m "feat(migration-engine): split backend_projection into desired (store) + current (backend) sources"
```

---

### Task 3: Switch `phase_ready` / `phase_blocked` to the store source [specialist: none]

**Charter capability:** Engine reads topology from the inventory store
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Modify: `extensions/data-migration/engine/phase_ready.py`
- Modify: `extensions/data-migration/engine/phase_blocked.py`
- Test: `extensions/data-migration/engine/tests/test_phase_ready.py`, `extensions/data-migration/engine/tests/test_phase_blocked.py`

**Tests:** `extensions/data-migration/engine/tests/test_phase_ready.py`

**Context to load:**
- `engine/phase_ready.py`, `engine/phase_blocked.py` (full — note the existing `_resolve_source(args, source)` seam and `--backend` flag)
- Task 1's `InventoryStoreSource`

**Design:** Add `--store-dir` (default `inventory`) to each parser. Change `_resolve_source` so that when no source is injected, it constructs `InventoryStoreSource(args.project_root, args.store_dir)` instead of `resolve_backend(...)`. Keep the injected-source seam (`source=` kwarg to `run`) untouched so existing fake-backed tests still inject. Remove `--backend` from these two read CLIs (topology no longer comes from the backend) OR leave it inert — prefer removing it to avoid a misleading flag; update tests accordingly. Empty/absent store → empty frontier, exit 0.

- [ ] **Write failing test**

```python
def test_phase_ready_default_source_reads_store(tmp_path, capsys):
    # seed an inventory store, run phase_ready with NO injected source + --store-dir
    # assert frontier reflects store entities
def test_phase_ready_empty_store_empty_frontier_exit0(tmp_path, capsys):
    rc = phase_ready.main([... "--store-dir", str(empty_dir)])
    assert rc == 0 and json.loads(out)["frontier"] == []
```

- [ ] **Verify test fails**

Run: `cd extensions/data-migration/engine && python -m pytest tests/test_phase_ready.py tests/test_phase_blocked.py -q`
Expected: FAIL — `--store-dir` unrecognized / default still backend-backed

- [ ] **Implement**

Add `--store-dir`, switch `_resolve_source` default to `InventoryStoreSource` in both CLIs.

- [ ] **Verify test passes**

Run: `cd extensions/data-migration/engine && python -m pytest tests/test_phase_ready.py tests/test_phase_blocked.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/phase_ready.py extensions/data-migration/engine/phase_blocked.py extensions/data-migration/engine/tests/test_phase_ready.py extensions/data-migration/engine/tests/test_phase_blocked.py
git commit -m "feat(migration-engine): read phase_ready/phase_blocked topology from inventory store via --store-dir"
```

---

### Task 4: Switch `project_status` to store-desired + backend-current [specialist: none]

**Charter capability:** Engine reads topology from the inventory store
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1, Task 2
**Files:**
- Modify: `extensions/data-migration/engine/project_status.py`
- Test: `extensions/data-migration/engine/tests/test_project_status_cli.py`

**Tests:** `extensions/data-migration/engine/tests/test_project_status_cli.py`

**Context to load:**
- `engine/project_status.py` (full — `_resolve_adapter`, `run`, dry-run diff block)
- Task 2's two-source `bp.project(...)`

**Design:** Add `--store-dir` (default `inventory`). Construct an `InventoryStoreSource(project_root, store_dir)` as the *desired* source; keep `resolve_backend(--backend)` as the `StatusSink` AND the *current* source for the diff. Wire `bp.project(contract, desired_source=store, current_source=backend, sink=backend, ...)` and update the dry-run block's `derive_desired_*` (store) vs `_current_*` (backend) calls accordingly. `--dry-run` still issues zero writes. Keep the injected `source=`/`sink=` seam for tests.

- [ ] **Write failing test**

```python
def test_project_status_desired_from_store_current_from_backend(tmp_path, capsys):
    # seed store with entities; backend starts empty; project -> upserts reflect store truth
def test_project_status_dry_run_no_writes(tmp_path):
    # --dry-run reports would-be mutations, backend unchanged
```

- [ ] **Verify test fails**

Run: `cd extensions/data-migration/engine && python -m pytest tests/test_project_status_cli.py -q`
Expected: FAIL — `--store-dir` unrecognized / project() signature mismatch

- [ ] **Implement**

Add `--store-dir`, build the store desired-source, pass two sources to `bp.project`, fix the dry-run diff calls.

- [ ] **Verify test passes**

Run: `cd extensions/data-migration/engine && python -m pytest tests/test_project_status_cli.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/project_status.py extensions/data-migration/engine/tests/test_project_status_cli.py
git commit -m "feat(migration-engine): project_status derives desired from store, diffs against backend"
```

---

### Task 5: Fixture-target — frontier/projection over the `adev-migrations-eval` store [specialist: none]

**Charter capability:** Engine reads topology from the inventory store
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1, Task 2, Task 3, Task 4
**Files:**
- Create: `extensions/data-migration/engine/tests/test_store_topology_fixture_target.py`

**Tests:** `extensions/data-migration/engine/tests/test_store_topology_fixture_target.py`

**Context to load:**
- `engine/tests/test_frontier_fixture_target.py` (the existing fixture-target pattern: real `contracts/migration-phases.yaml`, the `adev-migrations-eval` staging + `order_summary` entity set, `default_required_upstream_phase: VERIFY`)
- `fixtures/adev-migrations-eval`
- Task 1's `InventoryStoreSource`; `engine/inventory/store.py` (`InventoryStore.write()` to seed)

**Design:** Mirror `test_frontier_fixture_target.py` but seed an **inventory store** (via `InventoryStore(tmp_path, "inventory").write([StoreRecord(...), ...])` for the three `ingestion_pipeline` staging entities + `transformation_pipeline:order_summary` with the staging upstreams) instead of registering a `FakeBackend`. Run `phase_ready`/`phase_blocked` with `--store-dir inventory` (default source = `InventoryStoreSource`) and assert: gate-held below VERIFY excludes `order_summary`; gate-released at VERIFY admits it. Charter non-negotiable: at least one acceptance check runs the frontier against the fixture's store.

- [ ] **Write failing test**

```python
def test_frontier_over_seeded_store_gate_held(tmp_path, capsys):
    # seed store with staging (LOAD) + order_summary; assert order_summary excluded
def test_frontier_over_seeded_store_gate_released(tmp_path, capsys):
    # staging stamped to VERIFY; assert order_summary enters frontier
```

- [ ] **Verify test fails**

Run: `cd extensions/data-migration/engine && python -m pytest tests/test_store_topology_fixture_target.py -q`
Expected: FAIL — assertions fail until the store-backed wiring (Tasks 1-4) is in place, or test module not yet created

- [ ] **Implement**

Author the fixture-target test seeding the store via the `InventoryStore` API and exercising the store-default CLIs.

- [ ] **Verify test passes**

Run: `cd extensions/data-migration/engine && python -m pytest tests/test_store_topology_fixture_target.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/tests/test_store_topology_fixture_target.py
git commit -m "test(migration-engine): fixture-target frontier over adev-migrations-eval inventory store"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `cd extensions/data-migration/engine && python -m pytest -q` (and the full `pytest -q` from repo root)
- Lint passes: `ruff check .`
- Access-surface guard green: `python -m pytest tests/test_inventory_access_surface_guard.py -q` (no `_ALLOWLIST` change; `source.py` routes through the `InventoryStore` API)
- Core algorithms unchanged: `derive_edges`/`detect_cycle`/`compute_ready`/`compute_blocked` in `dependency_graph.py` are byte-for-byte unchanged (diff confirms only signatures consuming the protocol)
- All acceptance criteria from the spec satisfied (incl. the charter-level fixture-target check against `adev-migrations-eval`'s store)
