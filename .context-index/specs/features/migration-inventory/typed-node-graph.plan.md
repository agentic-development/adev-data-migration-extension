<!-- partial_schema: plan@1 -->

# Implementation Plan: Typed-node InventoryGraph + chokepoint

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-inventory/charter.md
> **Spec:** .context-index/specs/features/migration-inventory/typed-node-graph.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-23)
> **Platform:** adev extension (Python 3.11+), stdlib-first, pytest

**Goal:** Build an in-memory `InventoryGraph` from the inventory store where every entity is a typed node and every declared upstream is a directed edge, with all node insertion funneled through a single `_add_typed_node` chokepoint enforcing a closed `NODE_TYPES` taxonomy.

**Architecture:** A new `engine/inventory/graph.py` module consumes already-validated `StoreRecord`s from the existing `InventoryStore` (no re-validation of the id grammar — the store is the sole validator). `InventoryGraph` is a pure function of the store: it rebuilds an internal node/edge structure on every construction with no private cross-call state. The lone `_add_typed_node` method is the only node-insertion path; it rejects any `node_type ∉ NODE_TYPES = {entity, phase_event}` with `INVALID_NODE_TYPE`. Construction is iterative (no recursion) so an adversarial deep/wide graph cannot exhaust the Python stack. Graph *algorithms* are explicitly out of scope (pluggable backend, separate spec); this plan owns construction, the chokepoint, the closed taxonomy, self-edge defenses, and dangling-upstream placeholder materialization (counted, not double-counted with the store's own dangling count). A build-failing grep guard test forbids any node insertion that bypasses the chokepoint.

> **Review note carried forward (PASS_WITH_NOTES):** `phase_event` is RESERVED in the enum but has no v1 producer — no task constructs a `phase_event` node; it exists only so the chokepoint's closed set reserves taxonomy space. Id-grammar validation is delegated to the store and must NOT be re-done in the graph. The graph materializes each dangling upstream as a `placeholder=True` node but must not re-count it (the store already counts dangling upstreams; the graph reports its own placeholder count without double-counting).

---

## File Structure

**Create:**
- `extensions/data-migration/engine/inventory/graph.py` — `InventoryGraph`, `NODE_TYPES`, `_add_typed_node` chokepoint, `INVALID_NODE_TYPE` error, iterative construction + placeholder/self-edge handling, build summary.
- `extensions/data-migration/engine/tests/test_inventory_graph.py` — unit tests for taxonomy, chokepoint, construction, edges, self-edge drop, placeholder materialization, purity/idempotency.
- `extensions/data-migration/engine/tests/test_inventory_graph_guard.py` — build-failing grep guard test forbidding node insertion outside the chokepoint.
- `extensions/data-migration/engine/tests/test_inventory_graph_fixture_target.py` — fixture-target test building the graph from the `adev-migrations-eval` entity set.

**Modify:**
- `extensions/data-migration/engine/inventory/__init__.py` — re-export `InventoryGraph`, `NODE_TYPES`, `INVALID_NODE_TYPE`.
- `extensions/data-migration/engine/inventory/errors.py` — add the `INVALID_NODE_TYPE` named error code constant and `__all__` entry (graph errors reuse the existing `StoreError` exit-coded convention).

**Reference (read, do not modify):**
- `extensions/data-migration/engine/inventory/store.py` — `InventoryStore.read()` is the record source; `_dangling_upstreams` shows the store's existing dangling count (do not double-count).
- `extensions/data-migration/engine/inventory/record.py` — `StoreRecord{id, entity_type, upstreams[], metadata{}}`; `validate_id` is the SOLE id validator (do not re-validate).
- `extensions/data-migration/engine/inventory/errors.py` — `StoreError(code, message)` rendering + exit-code convention to mirror.
- `extensions/data-migration/engine/tests/test_inventory_fixture_target.py` — the fixture-target pattern + canonical `adev-migrations-eval` entity set to mirror.
- `extensions/data-migration/engine/tests/test_inventory_path_safety.py` — the existing in-repo grep/guard test style to mirror for the chokepoint guard.

---

## Context Packets

### Task 1 Context (INVALID_NODE_TYPE error code)
- Spec: `typed-node-graph.spec.md` (Error Cases table; `INVALID_NODE_TYPE` row)
- Charter: `migration-inventory/charter.md` (capability: Typed-node graph core + chokepoint)
- Source: `engine/inventory/errors.py` (full — mirror the named-constant + `StoreError` pattern, exit code 2)

### Task 2 Context (NODE_TYPES enum + _add_typed_node chokepoint)
- Spec: `typed-node-graph.spec.md` (Behavioral Contract; criteria 1, 3, 6; `phase_event` reserved paragraph)
- Source: `engine/inventory/errors.py` (signatures — `StoreError`, `INVALID_NODE_TYPE` from Task 1)
- Source: `engine/inventory/record.py` (`StoreRecord` shape — signatures only)

### Task 3 Context (graph construction: nodes + edges, iterative)
- Spec: `typed-node-graph.spec.md` (Behaviors 1-2, 7; criteria 1, 2, 6; iterative-traversal paragraph; Postconditions)
- Source: `engine/inventory/store.py` (`InventoryStore.read()` — full)
- Source: `engine/inventory/record.py` (`StoreRecord` — full)
- Reference: `engine/dependency_graph.py` (downstream→upstream edge orientation convention — read, do not import)

### Task 4 Context (self-edge drop + dangling-upstream placeholder + summary)
- Spec: `typed-node-graph.spec.md` (Behaviors 5-6; criteria 2, 5; dangling/double-count paragraph; Error Cases dangling row exit 0)
- Source: `engine/inventory/store.py` (`_dangling_upstreams` — full; understand the store's existing count to avoid double-counting)

### Task 5 Context (grep guard test)
- Spec: `typed-node-graph.spec.md` (criterion 4; Behavior 4; Error Cases "Node added outside the chokepoint" row)
- Source: `engine/tests/test_inventory_path_safety.py` (existing in-repo guard-test style to mirror)
- Source: `engine/inventory/graph.py` (the file under guard — from Tasks 2-4)

### Task 6 Context (unit + fixture-target tests)
- Spec: `typed-node-graph.spec.md` (all Acceptance Criteria; criterion 7 fixture target)
- Source: `engine/tests/test_inventory_fixture_target.py` (fixture-target pattern + canonical eval entity set)
- Fixture: `fixtures/adev-migrations-eval/` (skip-if-absent guard pattern)

---

## Parallelization

- Group A (sequential): Task 1 → Task 2 → Task 3 → Task 4 (all touch `graph.py` / `errors.py`; strict build-up order)
- Group B (after Group A): Task 5 (guard test — depends on `graph.py` existing)
- Group C (after Group A): Task 6 (unit + fixture tests — depends on `graph.py` existing)

Groups B and C can run in parallel with each other once Group A completes; both read `graph.py` but neither modifies it.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | `INVALID_NODE_TYPE` error code | small | unit | — | 0 create, 1 modify |
| 2 | `NODE_TYPES` enum + `_add_typed_node` chokepoint | small | unit | Task 1 | 1 create, 1 modify |
| 3 | Graph construction (nodes + edges, iterative) | medium | unit | Task 2 | 0 create, 1 modify |
| 4 | Self-edge drop + dangling placeholder + summary | medium | unit | Task 3 | 0 create, 1 modify |
| 5 | Grep guard test (chokepoint enforcement) | small | unit | Task 2 | 1 create, 0 modify |
| 6 | Unit + fixture-target tests | medium | unit | Task 4 | 2 create, 0 modify |

---

## Task Structure

### Task 1: `INVALID_NODE_TYPE` error code [specialist: none]

**Charter capability:** Typed-node graph core + chokepoint
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/inventory/errors.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_graph.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_graph.py`

**Context to load:**
- `engine/inventory/errors.py` (mirror the named-constant + `StoreError` + exit-code-2 pattern)

- [ ] **Write failing test**

```python
# test_inventory_graph.py
from inventory.errors import INVALID_NODE_TYPE, StoreError

def test_invalid_node_type_constant_is_self_named():
    assert INVALID_NODE_TYPE == "INVALID_NODE_TYPE"

def test_store_error_renders_invalid_node_type_with_value():
    err = StoreError(INVALID_NODE_TYPE, "epic")
    assert str(err) == "INVALID_NODE_TYPE:epic"
    assert err.exit_code == 2
```

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_inventory_graph.py -q`
Expected: FAIL — `ImportError: cannot import name 'INVALID_NODE_TYPE'`

- [ ] **Implement**

Add the constant alongside the existing inventory error codes and to `__all__`:

```python
INVALID_NODE_TYPE = "INVALID_NODE_TYPE"
```

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/test_inventory_graph.py -q`
Expected: PASS

- [ ] **Commit**

Branch (if not already created): `feat/migration-inventory/typed-node-graph`

```bash
git add extensions/data-migration/engine/inventory/errors.py extensions/data-migration/engine/tests/test_inventory_graph.py
git commit -m "feat(migration-inventory): add INVALID_NODE_TYPE error code"
```

---

### Task 2: `NODE_TYPES` enum + `_add_typed_node` chokepoint [specialist: none]

**Charter capability:** Typed-node graph core + chokepoint
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Create: `extensions/data-migration/engine/inventory/graph.py`
- Modify: `extensions/data-migration/engine/inventory/__init__.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_graph.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_graph.py`

**Context to load:**
- `engine/inventory/errors.py` (`StoreError`, `INVALID_NODE_TYPE`)
- `engine/inventory/record.py` (`StoreRecord` shape)
- Spec Behavioral Contract + the `phase_event` reserved paragraph (do NOT construct `phase_event` nodes — only reserve it in the closed set)

- [ ] **Write failing test**

```python
def test_node_types_is_closed_set():
    from inventory.graph import NODE_TYPES
    assert NODE_TYPES == {"entity", "phase_event"}

def test_add_typed_node_accepts_entity():
    from inventory.graph import InventoryGraph
    g = InventoryGraph.__new__(InventoryGraph)
    g._init_empty()  # internal helper exposed for testing the chokepoint in isolation
    g._add_typed_node("table:a", "entity", entity_type="table", metadata={}, placeholder=False)
    assert g.has_node("table:a")

def test_add_typed_node_rejects_unknown_type():
    from inventory.graph import InventoryGraph
    from inventory.errors import StoreError
    g = InventoryGraph.__new__(InventoryGraph)
    g._init_empty()
    with pytest.raises(StoreError) as exc:
        g._add_typed_node("epic:1", "epic", entity_type="epic", metadata={}, placeholder=False)
    assert exc.value.code == "INVALID_NODE_TYPE"
    assert "epic" in str(exc.value)
```

> The implementer may adjust the exact in-isolation construction helper (`_init_empty`) to match the chosen internal representation, as long as the chokepoint is exercisable without a full store build and `phase_event` remains accepted-by-taxonomy but unproduced.

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_inventory_graph.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'inventory.graph'`

- [ ] **Implement**

Create `graph.py` with the closed `NODE_TYPES = {"entity", "phase_event"}` frozenset/set and the lone `_add_typed_node(self, node_id, node_type, *, entity_type, metadata, placeholder)` method: validate `node_type in NODE_TYPES` (else `raise StoreError(INVALID_NODE_TYPE, node_type)`), then insert into the internal node store carrying `id`, `entity_type`, `metadata`, `placeholder` as attributes. Provide `has_node` / node-accessor helpers. Do NOT re-validate the id grammar (delegated to the store). Re-export `InventoryGraph`, `NODE_TYPES`, `INVALID_NODE_TYPE` from `inventory/__init__.py`.

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/test_inventory_graph.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/graph.py extensions/data-migration/engine/inventory/__init__.py extensions/data-migration/engine/tests/test_inventory_graph.py
git commit -m "feat(migration-inventory): add NODE_TYPES enum and _add_typed_node chokepoint"
```

---

### Task 3: Graph construction — nodes + edges (iterative) [specialist: none]

**Charter capability:** Typed-node graph core + chokepoint
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Modify: `extensions/data-migration/engine/inventory/graph.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_graph.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_graph.py`

**Context to load:**
- `engine/inventory/store.py` (`InventoryStore.read()`)
- `engine/inventory/record.py` (`StoreRecord`)
- `engine/dependency_graph.py` (downstream→upstream edge orientation — read only, do not import)
- Spec Behaviors 1, 2, 7; iterative-traversal paragraph; Postconditions

- [ ] **Write failing test**

```python
def test_each_entity_becomes_one_entity_node_with_attrs(tmp_path):
    # build a store with two entities (a depends on b), then build the graph
    g = _build_graph(tmp_path, records=[
        StoreRecord(id="table:b", entity_type="table"),
        StoreRecord(id="table:a", entity_type="table", upstreams=["table:b"],
                    metadata={"k": "v"}),
    ])
    assert g.node_type("table:a") == "entity"
    assert g.entity_type("table:a") == "table"
    assert g.metadata("table:a") == {"k": "v"}
    assert g.node_count() == 2

def test_upstream_becomes_downstream_to_upstream_edge(tmp_path):
    g = _build_graph(tmp_path, records=[
        StoreRecord(id="table:b", entity_type="table"),
        StoreRecord(id="table:a", entity_type="table", upstreams=["table:b"]),
    ])
    assert g.has_edge("table:a", "table:b")   # downstream -> upstream
    assert not g.has_edge("table:b", "table:a")

def test_rebuild_is_identical_pure_function(tmp_path):
    recs = [StoreRecord(id="table:a", entity_type="table")]
    g1 = _build_graph(tmp_path, records=recs)
    g2 = _build_graph(tmp_path, records=recs)
    assert g1.nodes() == g2.nodes()
    assert g1.edges() == g2.edges()
```

> `_build_graph` is a test helper that seeds the store (via `to_canonical_jsonl`) and calls the public `InventoryGraph.from_store(store)` constructor (final accessor/constructor names are the implementer's choice; keep them consistent with the spec's "pure function of the store").

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_inventory_graph.py -q`
Expected: FAIL — `AttributeError`/`no constructor from_store`

- [ ] **Implement**

Add the public constructor (e.g. `from_store(store)` / `__init__(store)`) that reads records via `store.read()` and, using ONLY `_add_typed_node`, adds one `entity` node per record (attrs: `id`, `entity_type`, `metadata`). Then in a second iterative pass add directed `downstream → upstream` edges. Use iterative loops only — no recursion (spec: avoid stack exhaustion). Provide read accessors (`node_type`, `entity_type`, `metadata`, `has_edge`, `nodes`, `edges`, `node_count`). Self-edge/placeholder handling is added in Task 4.

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/test_inventory_graph.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/graph.py extensions/data-migration/engine/tests/test_inventory_graph.py
git commit -m "feat(migration-inventory): build typed nodes and downstream-to-upstream edges from the store"
```

---

### Task 4: Self-edge drop + dangling-upstream placeholder + build summary [specialist: none]

**Charter capability:** Typed-node graph core + chokepoint
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 3
**Files:**
- Modify: `extensions/data-migration/engine/inventory/graph.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_graph.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_graph.py`

**Context to load:**
- `engine/inventory/store.py` (`_dangling_upstreams` — understand the store's existing count; do NOT double-count)
- Spec Behaviors 5, 6; criteria 2, 5; dangling/double-count paragraph; Error Cases dangling row (exit 0, build continues)

- [ ] **Write failing test**

```python
def test_self_edge_is_dropped(tmp_path):
    g = _build_graph(tmp_path, records=[
        StoreRecord(id="table:a", entity_type="table", upstreams=["table:a"]),
    ])
    assert not g.has_edge("table:a", "table:a")
    assert g.edge_count() == 0

def test_dangling_upstream_becomes_placeholder_node_and_is_counted(tmp_path):
    g = _build_graph(tmp_path, records=[
        StoreRecord(id="table:a", entity_type="table", upstreams=["table:ghost"]),
    ])
    assert g.is_placeholder("table:ghost") is True
    assert g.node_type("table:ghost") == "entity"        # placeholder is an entity node
    assert g.has_edge("table:a", "table:ghost")          # edge added after placeholder
    summary = g.build_summary()
    assert summary["placeholder_count"] == 1
    assert "table:ghost" in summary["placeholders"]

def test_real_entity_is_not_placeholder(tmp_path):
    g = _build_graph(tmp_path, records=[
        StoreRecord(id="table:b", entity_type="table"),
        StoreRecord(id="table:a", entity_type="table", upstreams=["table:b"]),
    ])
    assert g.is_placeholder("table:b") is False
    assert g.build_summary()["placeholder_count"] == 0
```

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_inventory_graph.py -q`
Expected: FAIL — `AttributeError: is_placeholder` / placeholder not materialized

- [ ] **Implement**

In the edge pass: skip any upstream equal to the downstream id (self-edge drop) before emitting the edge. For an upstream with no entity record, first add a `placeholder=True` `entity` node through `_add_typed_node` (idempotent — do not re-add if already present), then add the edge. Track materialized placeholder ids and expose `is_placeholder(id)` + `build_summary()` returning at least `{placeholder_count, placeholders, node_count, edge_count}`. The graph counts only its own materialized placeholders; it does not re-derive or echo the store's dangling count (no double-count). Dangling upstreams do not fail the build (exit 0).

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/test_inventory_graph.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/graph.py extensions/data-migration/engine/tests/test_inventory_graph.py
git commit -m "feat(migration-inventory): drop self-edges and materialize dangling upstreams as placeholders"
```

---

### Task 5: Grep guard test — chokepoint enforcement [specialist: none]

**Charter capability:** Typed-node graph core + chokepoint
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Create: `extensions/data-migration/engine/tests/test_inventory_graph_guard.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_graph_guard.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_graph_guard.py`

**Context to load:**
- `engine/tests/test_inventory_path_safety.py` (existing in-repo guard-test style)
- `engine/inventory/graph.py` (the file under guard)
- Spec criterion 4; Behavior 4; Error Cases "Node added outside the chokepoint" row

- [ ] **Write failing test**

```python
# Scans graph.py source: the only place that writes to the internal node container
# must be the body of _add_typed_node. Any other node-insertion site fails the build,
# naming the offending line.
def test_no_node_insertion_bypasses_the_chokepoint():
    src = (GRAPH_PY).read_text(encoding="utf-8")
    offenders = _find_node_insertions_outside_chokepoint(src)
    assert offenders == [], (
        "node insertion outside _add_typed_node chokepoint at: "
        + "; ".join(offenders)
    )
```

> The implementer chooses the concrete grep signature for the internal node container (e.g. the attribute name `self._nodes[...] =` or the backend `add_node(` call), mirroring how `test_inventory_path_safety.py` asserts on source structure. The test MUST name the offending location(s) on failure (Behavior 4) and MUST detect at least: a direct write to the node container outside `_add_typed_node`. Include a positive control (a deliberately-offending snippet string asserted to be caught by `_find_node_insertions_outside_chokepoint`) so the guard itself cannot silently pass.

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_inventory_graph_guard.py -q`
Expected: FAIL — guard helper not yet written / `NameError`

- [ ] **Implement**

Write the guard: read `graph.py`, locate the `_add_typed_node` body span, and flag any node-container write or backend `add_node` call outside that span, returning offender `line:text` strings. Assert the live `graph.py` has zero offenders, and assert the positive-control snippet is caught (proving the guard is not vacuous).

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/test_inventory_graph_guard.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/tests/test_inventory_graph_guard.py
git commit -m "test(migration-inventory): add grep guard forbidding node-add outside the chokepoint"
```

---

### Task 6: Unit completeness + fixture-target test [specialist: none]

**Charter capability:** Typed-node graph core + chokepoint
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 4
**Files:**
- Create: `extensions/data-migration/engine/tests/test_inventory_graph_fixture_target.py`
- Modify: `extensions/data-migration/engine/tests/test_inventory_graph.py` (fill any remaining criteria gaps)
- Test: `extensions/data-migration/engine/tests/test_inventory_graph_fixture_target.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_graph_fixture_target.py`

**Context to load:**
- `engine/tests/test_inventory_fixture_target.py` (fixture-target pattern + canonical eval entity set + skip-if-absent guard)
- `fixtures/adev-migrations-eval/`
- Spec Acceptance Criteria (esp. criterion 6: table+pipeline both `node_type="entity"`; criterion 7: fixture target)

- [ ] **Write failing test**

```python
# test_inventory_graph_fixture_target.py — mirrors test_inventory_fixture_target.py
pytestmark = pytest.mark.skipif(
    not (FIXTURE_ROOT / "dbt_project").exists(),
    reason="adev-migrations-eval fixture submodule not checked out",
)

def test_graph_built_from_eval_fixture(tmp_path):
    _seed(tmp_path / "inventory")           # same 3 staging + order_summary entity set
    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    g = InventoryGraph.from_store(store)
    # all four are entity nodes; pipelines distinguished only by entity_type attr
    assert g.node_count() == 4
    assert all(g.node_type(n) == "entity" for n in g.nodes())
    assert g.entity_type(_SUMMARY) == "transformation_pipeline"
    assert g.entity_type(_STAGING[0]) == "ingestion_pipeline"
    for s in _STAGING:
        assert g.has_edge(_SUMMARY, s)       # order_summary -> each staging
    assert g.build_summary()["placeholder_count"] == 0   # closed fixture topology

def test_table_and_pipeline_both_entity_distinguished_by_attr(tmp_path):
    _seed_mixed(tmp_path / "inventory")      # one table:* and one pipeline:* record
    store = InventoryStore(project_root=tmp_path, store_dir="inventory")
    g = InventoryGraph.from_store(store)
    types = {g.node_type(n) for n in g.nodes()}
    assert types == {"entity"}
    assert {g.entity_type(n) for n in g.nodes()} == {"table", "transformation_pipeline"}
```

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_inventory_graph_fixture_target.py -q`
Expected: FAIL — accessors/constructor referenced before final shape, or skip if fixture absent (then run the unit additions which must fail first)

- [ ] **Implement**

No production code change expected if Tasks 2-4 are complete; this task closes the acceptance-criteria coverage (criterion 6 mixed-type, criterion 7 fixture target) and adds the fixture-target module mirroring `test_inventory_fixture_target.py` (same canonical entity set, same skip-if-absent guard). Add any missing unit assertions to `test_inventory_graph.py` so every spec acceptance criterion has at least one test.

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/ -q`
Expected: PASS (fixture-target module SKIPS cleanly when the submodule is absent)

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/tests/test_inventory_graph_fixture_target.py extensions/data-migration/engine/tests/test_inventory_graph.py
git commit -m "test(migration-inventory): cover acceptance criteria and build graph from the eval fixture"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/engine/` or with that dir on `PYTHONPATH`, matching the existing inventory test invocation)
- Lint passes: `ruff check .`
- All acceptance criteria from the spec satisfied (each criterion mapped to a test in Tasks 1-6)
- Constitution: no boundary violations — new file lives inside the existing `engine/inventory/` package; no new services, no new runtime dependencies (stdlib-only; graph algorithms / rustworkx are explicitly out of scope, deferred to the pluggable-backend spec); credentials referenced by name only (metadata stays opaque and unechoed).
