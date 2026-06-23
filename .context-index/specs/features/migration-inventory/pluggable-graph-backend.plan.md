<!-- partial_schema: plan@1 -->

# Implementation Plan: Pluggable graph backend (rustworkx + stdlib) with parity suite

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-inventory/charter.md
> **Spec:** .context-index/specs/features/migration-inventory/pluggable-graph-backend.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-23)
> **Platform:** adev extension (Python 3.11+), stdlib-first, pytest

**Goal:** Provide the core graph-algorithm set (`upstream`, `downstream`, `ancestors`, `descendants`, `ready`, `blocked`, `detect_cycle`, `topological_sort`, `metrics`) behind one internal backend interface with two implementations — a mandatory **stdlib** backend (reusing only `dependency_graph.py`'s `derive_edges`/`detect_cycle`/traversal helpers) and an optional **rustworkx** backend — selected by availability, kept identical for the core set by one shared parity suite, with rustworkx-only extended algorithms gated by `BACKEND_UNSUPPORTED` on stdlib.

**Architecture:** A new `engine/inventory/backends/` sub-package defines an abstract `GraphBackend` interface and two concrete backends. Both consume the already-built `InventoryGraph` (nodes + downstream→upstream edges from `graph.py`) and operate over its edge set — they add algorithms, never re-derive topology. The **stdlib** backend builds adjacency dicts from `InventoryGraph.edges()` and implements the core set with iterative (non-recursive) traversal, reusing `dependency_graph.py`'s `derive_edges`/`detect_cycle` (the *plain* topological helpers) — explicitly **NOT** the engine's phase-gated `compute_ready`/`compute_blocked`, which require lifecycle-log + `gate_phase` state the inventory layer disclaims. `ready`/`blocked` are **purely topological** (a node is ready iff every upstream is present and resolved; blocked otherwise, naming the unsatisfied upstreams). The **rustworkx** backend implements the same core set over a `PyDiGraph` plus extended graph-native algorithms (e.g. SCC, centrality). A `select_backend()` factory returns rustworkx when `import rustworkx` succeeds, else stdlib, with an override hook for tests. Extended algorithms raise `BACKEND_UNSUPPORTED` on stdlib. All errors use the existing `StoreError` named-code / exit-0-or-2 convention (inventory emits only `0`/`2`). The rustworkx backend, its tests, and the parity suite's rustworkx leg are SKIP-gated on `import rustworkx` availability (rustworkx is NOT currently installed) — never failing. This plan also lands the **granted** rustworkx dependency amendment (pyproject optional-dependency + platform-context + constitution wording) and the ADR capturing the trade-off.

> **Review note carried forward (PASS_WITH_NOTES):** `ready`/`blocked` are TOPOLOGICAL (all-upstreams-resolved), NOT phase-gated — reuse ONLY `dependency_graph.py`'s `derive_edges`/`detect_cycle`/traversal, never the engine's phase-gated `compute_ready`/`compute_blocked`. `metrics` shape is pinned to `{node_count, edge_count, ready_count, blocked_count}`. Inventory algorithms emit only exit `0`/`2` (no `1`/`3`). Traversal is iterative. The stdlib backend is MANDATORY and fully tested; the rustworkx backend is OPTIONAL and SKIP-gated on import availability. The three approval gates noted in the review: `EntityRecord.metadata` and engine read-realignment are out of scope for this spec; the **rustworkx dependency amendment gate is GRANTED** and is implemented as Task 7 of this plan (pyproject/platform-context/constitution + ADR).

---

## File Structure

**Create:**
- `extensions/data-migration/engine/inventory/backends/__init__.py` — re-export `GraphBackend`, `select_backend`, `StdlibBackend`, `BACKEND_UNSUPPORTED`.
- `extensions/data-migration/engine/inventory/backends/base.py` — abstract `GraphBackend` interface: the core method surface + extended-algo hooks that default to raising `BACKEND_UNSUPPORTED`.
- `extensions/data-migration/engine/inventory/backends/stdlib.py` — `StdlibBackend`: core set over adjacency dicts from `InventoryGraph.edges()`, reusing `dependency_graph.derive_edges`/`detect_cycle`; iterative traversal.
- `extensions/data-migration/engine/inventory/backends/rustworkx_backend.py` — `RustworkxBackend`: core set over a `PyDiGraph` + extended (rustworkx-only) algorithms. Module import of `rustworkx` is lazy/guarded so the package imports cleanly when rustworkx is absent.
- `extensions/data-migration/engine/inventory/backends/factory.py` — `select_backend(graph, *, force=None)`: rustworkx if importable else stdlib; `force` override for tests; named error when a forced backend is unavailable.
- `extensions/data-migration/engine/tests/test_graph_backend_stdlib.py` — unit tests for the stdlib backend core set (always run).
- `extensions/data-migration/engine/tests/test_graph_backend_selection.py` — selection + override + forced-unavailable + extended-algo-gating tests (always run; rustworkx-present assertions SKIP-gated).
- `extensions/data-migration/engine/tests/test_graph_backend_parity.py` — the shared parity suite parameterized over both backends (stdlib leg always runs; rustworkx leg SKIP-gated on `import rustworkx`).
- `extensions/data-migration/engine/tests/test_graph_backend_rustworkx.py` — rustworkx-backend-specific tests incl. extended algos (entire module SKIP-gated on `import rustworkx`).
- `.context-index/adrs/0001-rustworkx-optional-graph-backend.md` — ADR capturing the rustworkx optional-dependency trade-off (the granted gate).

**Modify:**
- `extensions/data-migration/engine/inventory/errors.py` — add the `BACKEND_UNSUPPORTED` named error-code constant + `__all__` entry (reuses `StoreError`, exit 2).
- `extensions/data-migration/engine/inventory/__init__.py` — re-export the new backend surface (`GraphBackend`, `select_backend`, `BACKEND_UNSUPPORTED`).
- `extensions/data-migration/engine/inventory/graph.py` — add an `upstreams_of`/`downstreams_of` (or equivalent neighbour) accessor if not already derivable from `edges()`, so backends read adjacency through the graph rather than re-parsing records. *(Only if needed; `edges()` may already suffice.)*
- `extensions/data-migration/engine/pyproject.toml` — add `rustworkx` to a new `[project.optional-dependencies] graph = [...]` group (OPTIONAL — never a hard runtime dep). **[GRANTED GATE]**
- `.context-index/platform-context.yaml` — note rustworkx as an optional acceleration dependency in the stack section. **[GRANTED GATE]**
- `.context-index/constitution.md` — amend the stdlib-first wording (Conventions) + Portability framing to record rustworkx as an approved optional exception (mirroring the existing PyYAML exception precedent). **[GRANTED GATE]**

**Reference (read, do not modify):**
- `extensions/data-migration/engine/inventory/graph.py` — `InventoryGraph`: `nodes()`, `edges()` (downstream→upstream), `node_count()`, `edge_count()`, accessors. The graph is the topology source; backends never re-derive it.
- `extensions/data-migration/engine/dependency_graph.py` — `derive_edges`, `detect_cycle` (iterative DFS, `DEPENDENCY_CYCLE`, bounded members), `_bound_members`. Reuse the **plain topological** helpers ONLY; do NOT reuse `compute_ready`/`compute_blocked` (phase-gated).
- `extensions/data-migration/engine/inventory/errors.py` — `StoreError(code, message)` rendering + exit-code convention to mirror for `BACKEND_UNSUPPORTED`.
- `extensions/data-migration/engine/tests/test_inventory_graph_fixture_target.py` — fixture-target pattern + canonical `adev-migrations-eval` entity set + skip-if-absent guard to mirror.
- `extensions/data-migration/engine/pyproject.toml` — the existing PyYAML "approved exception to stdlib-first" precedent + optional-dependencies block shape to mirror.

---

## Context Packets

### Task 1 Context (`BACKEND_UNSUPPORTED` error code)
- Spec: `pluggable-graph-backend.spec.md` (Error Cases table; `BACKEND_UNSUPPORTED` row; criterion 4)
- Charter: `migration-inventory/charter.md` (capability: Pluggable graph backend)
- Source: `engine/inventory/errors.py` (full — mirror the named-constant + `StoreError` + exit-code-2 pattern)

### Task 2 Context (`GraphBackend` abstract interface)
- Spec: `pluggable-graph-backend.spec.md` (Behavioral Contract — the core method surface; extended-algo paragraph; criterion 4)
- Source: `engine/inventory/errors.py` (signatures — `StoreError`, `BACKEND_UNSUPPORTED` from Task 1)
- Source: `engine/inventory/graph.py` (signatures — `nodes()`, `edges()`, counts)

### Task 3 Context (stdlib backend — core set)
- Spec: `pluggable-graph-backend.spec.md` (Behavioral Contract; Behaviors 3, 4, 5, 6; `ready`/`blocked` topological paragraph; iterative-traversal behavior; metrics shape; criteria 2, 3, 6)
- Source: `engine/inventory/graph.py` (`InventoryGraph.edges()`/`nodes()` — full)
- Source: `engine/dependency_graph.py` (`derive_edges`, `detect_cycle`, `_bound_members` — full; reuse the plain helpers, NOT `compute_ready`/`compute_blocked`)
- Source: `engine/inventory/errors.py` (`StoreError`, `DEPENDENCY_CYCLE` convention — signatures)

### Task 4 Context (backend selection + override)
- Spec: `pluggable-graph-backend.spec.md` (Behaviors 1, 7, 8; criteria 1, 5; Error Cases "forced backend unavailable" row)
- Source: `engine/inventory/backends/stdlib.py` (from Task 3 — the default)
- Source: `engine/inventory/backends/base.py` (from Task 2 — the interface)

### Task 5 Context (rustworkx backend + extended algos)
- Spec: `pluggable-graph-backend.spec.md` (Behavioral Contract — `PyDiGraph` impl + extended algos; Behaviors 2, 3; criteria 2, 4)
- Source: `engine/inventory/backends/base.py` (the interface to implement)
- Source: `engine/inventory/backends/stdlib.py` (the parity reference for core-set semantics)
- External: rustworkx API (`PyDiGraph`, ancestors/descendants/topological_sort/SCC/centrality) — fetch current docs via context7 if signatures are uncertain

### Task 6 Context (parity suite + fixture target)
- Spec: `pluggable-graph-backend.spec.md` (parity contract; Behaviors 2, 3; criteria 2, 3; Error Cases parity-mismatch row; fixture-target quality attribute)
- Source: `engine/tests/test_inventory_graph_fixture_target.py` (fixture-target pattern + canonical eval entity set + skip-if-absent guard)
- Source: `engine/inventory/backends/factory.py` (forced-backend override to parameterize both legs)
- Fixture: `fixtures/adev-migrations-eval/`

### Task 7 Context (rustworkx dependency amendment + ADR — GRANTED GATE)
- Spec: `pluggable-graph-backend.spec.md` (System Constitution Reference; criterion 7; APPROVAL GATE comment)
- Charter: `migration-inventory/charter.md` (Dependencies table — rustworkx row; Quality Attributes — Portability)
- Source: `engine/pyproject.toml` (full — mirror the PyYAML approved-exception precedent + optional-dependencies block)
- Source: `.context-index/platform-context.yaml` (stack section)
- Source: `.context-index/constitution.md` (Conventions stdlib-first wording; the precedent for an approved dependency exception)

---

## Parallelization

- Group A (sequential): Task 1 → Task 2 → Task 3 → Task 4 (build up errors → interface → stdlib → selection; shared dependency chain).
- Group B (after Task 4): Task 5 (rustworkx backend — depends on the interface + stdlib parity reference).
- Group C (after Task 5): Task 6 (parity suite — needs both backends + selection override).
- Group D (independent): Task 7 (dependency amendment + ADR — touches only packaging/context-index files, no overlap with A/B/C). Can run in parallel with Group A from the start.

Group D runs concurrently with Groups A–C. Within A–C, order is strict.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | `BACKEND_UNSUPPORTED` error code | small | unit | — | 0 create, 1 modify |
| 2 | `GraphBackend` abstract interface | small | unit | Task 1 | 1 create, 1 modify |
| 3 | stdlib backend — core algorithm set | medium | unit | Task 2 | 1 create, 0 modify |
| 4 | Backend selection + test override | small | unit | Task 3 | 2 create, 1 modify |
| 5 | rustworkx backend + extended algos (SKIP-gated) | medium | unit | Task 4 | 2 create, 0 modify |
| 6 | Parity suite + fixture target | medium | unit | Task 5 | 1 create, 0 modify |
| 7 | rustworkx dependency amendment + ADR (GRANTED GATE) | small | unit | — | 1 create, 3 modify |

---

## Task Structure

### Task 1: `BACKEND_UNSUPPORTED` error code [specialist: none]

**Charter capability:** Pluggable graph backend (rustworkx + stdlib)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/inventory/errors.py`
- Test: `extensions/data-migration/engine/tests/test_graph_backend_stdlib.py`

**Tests:** `extensions/data-migration/engine/tests/test_graph_backend_stdlib.py`

**Context to load:**
- `engine/inventory/errors.py` (mirror the named-constant + `StoreError` + exit-code-2 pattern)

- [ ] **Write failing test**

```python
# test_graph_backend_stdlib.py
from inventory.errors import BACKEND_UNSUPPORTED, StoreError

def test_backend_unsupported_constant_is_self_named():
    assert BACKEND_UNSUPPORTED == "BACKEND_UNSUPPORTED"

def test_store_error_renders_backend_unsupported_with_algo_name():
    err = StoreError(BACKEND_UNSUPPORTED, "strongly_connected_components")
    assert str(err) == "BACKEND_UNSUPPORTED:strongly_connected_components"
    assert err.exit_code == 2
```

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_stdlib.py -q`
Expected: FAIL — `ImportError: cannot import name 'BACKEND_UNSUPPORTED'`

- [ ] **Implement**

Add the constant alongside the existing inventory error codes and to `__all__`:

```python
BACKEND_UNSUPPORTED = "BACKEND_UNSUPPORTED"
```

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_stdlib.py -q`
Expected: PASS

- [ ] **Commit**

Branch (if not already created): `feat/migration-inventory/pluggable-graph-backend`

```bash
git add extensions/data-migration/engine/inventory/errors.py extensions/data-migration/engine/tests/test_graph_backend_stdlib.py
git commit -m "feat(migration-inventory): add BACKEND_UNSUPPORTED error code"
```

---

### Task 2: `GraphBackend` abstract interface [specialist: none]

**Charter capability:** Pluggable graph backend (rustworkx + stdlib)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Create: `extensions/data-migration/engine/inventory/backends/base.py`
- Modify: `extensions/data-migration/engine/inventory/backends/__init__.py` (create the sub-package `__init__.py`)
- Test: `extensions/data-migration/engine/tests/test_graph_backend_stdlib.py`

**Tests:** `extensions/data-migration/engine/tests/test_graph_backend_stdlib.py`

**Context to load:**
- `engine/inventory/errors.py` (`StoreError`, `BACKEND_UNSUPPORTED`)
- `engine/inventory/graph.py` (`nodes()`, `edges()`, counts — the topology the backend reads)
- Spec Behavioral Contract (the core method surface) + extended-algo paragraph

- [ ] **Write failing test**

```python
def test_graph_backend_declares_core_method_surface():
    from inventory.backends.base import GraphBackend
    core = {"upstream", "downstream", "ancestors", "descendants",
            "ready", "blocked", "detect_cycle", "topological_sort", "metrics"}
    assert core <= set(dir(GraphBackend))

def test_extended_algos_default_to_backend_unsupported():
    # The base provides extended-algo hooks that raise BACKEND_UNSUPPORTED by default;
    # only the rustworkx backend overrides them.
    from inventory.backends.base import GraphBackend
    from inventory.errors import StoreError
    # A minimal concrete subclass implementing only the core set inherits the
    # extended-algo default-raise behavior.
    backend = _make_core_only_backend()  # test helper: stdlib instance or stub
    with pytest.raises(StoreError) as exc:
        backend.strongly_connected_components()
    assert exc.value.code == "BACKEND_UNSUPPORTED"
    assert "strongly_connected_components" in str(exc.value)
```

> The implementer chooses whether `GraphBackend` is an ABC with abstract core methods + concrete-default extended hooks, or a Protocol + a mixin for the default-raise. The contract: the nine core methods are part of the surface, and every extended (rustworkx-only) algorithm raises `BACKEND_UNSUPPORTED` naming the algorithm unless a backend overrides it. The exact extended-algo names (`strongly_connected_components`, `betweenness_centrality`, …) are the implementer's choice as long as at least one is exercised here and overridden in Task 5.

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_stdlib.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'inventory.backends'`

- [ ] **Implement**

Create the `inventory/backends/` sub-package (`__init__.py`) and `base.py` defining `GraphBackend` with the nine core methods (`upstream`, `downstream`, `ancestors`, `descendants`, `ready`, `blocked`, `detect_cycle`, `topological_sort`, `metrics`) as the contract surface, plus extended-algo hooks whose default implementation raises `StoreError(BACKEND_UNSUPPORTED, <algo_name>)`. Backends receive the `InventoryGraph` (or its edge/node set) at construction. Re-export `GraphBackend` from the sub-package `__init__.py`.

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_stdlib.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/backends/ extensions/data-migration/engine/tests/test_graph_backend_stdlib.py
git commit -m "feat(migration-inventory): add GraphBackend interface with default BACKEND_UNSUPPORTED extended hooks"
```

---

### Task 3: stdlib backend — core algorithm set [specialist: none]

**Charter capability:** Pluggable graph backend (rustworkx + stdlib)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Create: `extensions/data-migration/engine/inventory/backends/stdlib.py`
- Test: `extensions/data-migration/engine/tests/test_graph_backend_stdlib.py`

**Tests:** `extensions/data-migration/engine/tests/test_graph_backend_stdlib.py`

**Context to load:**
- `engine/inventory/graph.py` (`InventoryGraph.edges()` / `nodes()`)
- `engine/dependency_graph.py` (`derive_edges`, `detect_cycle`, `_bound_members` — reuse the PLAIN topological helpers; do NOT use `compute_ready`/`compute_blocked`)
- Spec Behaviors 3, 4, 5, 6; `ready`/`blocked` topological paragraph; iterative-traversal behavior; metrics shape; criteria 2, 3, 6

- [ ] **Write failing test**

```python
from inventory.backends.stdlib import StdlibBackend
from inventory.errors import StoreError

# Graph: a -> b -> c (downstream -> upstream); c is a root, a is a leaf.
def _g(edges, nodes):
    # build a real InventoryGraph (or a thin stub exposing nodes()/edges())
    ...

def test_upstream_downstream_ancestors_descendants():
    g = _g(edges={("a","b"),("b","c")}, nodes={"a","b","c"})
    be = StdlibBackend(g)
    assert be.upstream("a") == ["b"]          # direct upstream
    assert be.ancestors("a") == ["b","c"]     # transitive upstreams (sorted)
    assert be.downstream("c") == ["b"]        # direct downstream
    assert be.descendants("c") == ["a","b"]   # transitive downstreams (sorted)

def test_ready_is_topological_all_upstreams_resolved():
    # ready = nodes whose every upstream is present and resolved (purely topological,
    # NO phase/lifecycle gating). Root c (no upstreams) is ready; a/b have upstreams.
    g = _g(edges={("a","b"),("b","c")}, nodes={"a","b","c"})
    be = StdlibBackend(g)
    assert "c" in be.ready()
    blocked = be.blocked()
    # blocked names the unsatisfied upstreams for each blocked node
    assert any(row["node"] == "b" and "c" in row["blocking_upstreams"] for row in blocked) \
        or "b" in {r["node"] for r in blocked}

def test_topological_sort_and_detect_cycle_and_metrics():
    g = _g(edges={("a","b"),("b","c")}, nodes={"a","b","c"})
    be = StdlibBackend(g)
    order = be.topological_sort()
    assert order.index("c") < order.index("b") < order.index("a")  # upstream-first
    be.detect_cycle()  # no raise on a DAG
    m = be.metrics()
    assert set(m) == {"node_count", "edge_count", "ready_count", "blocked_count"}
    assert m["node_count"] == 3 and m["edge_count"] == 2

def test_detect_cycle_raises_dependency_cycle_bounded():
    g = _g(edges={("a","b"),("b","a")}, nodes={"a","b"})
    be = StdlibBackend(g)
    with pytest.raises(StoreError) as exc:   # or LifecycleError, per reuse choice
        be.detect_cycle()
    assert exc.value.code == "DEPENDENCY_CYCLE"

def test_traversal_is_iterative_on_deep_graph():
    # A long chain (e.g. 5000 nodes) must not raise RecursionError.
    n = 5000
    edges = {(f"n{i}", f"n{i+1}") for i in range(n - 1)}
    nodes = {f"n{i}" for i in range(n)}
    be = StdlibBackend(_g(edges, nodes))
    assert len(be.ancestors("n0")) == n - 1   # no RecursionError
```

> Exact return container shapes (list vs sorted list; the `blocked` row schema naming the unsatisfied upstreams) are the implementer's choice **but must be pinned here so the parity suite (Task 6) can assert identical results across backends.** `ready`/`blocked` MUST be purely topological — never read the lifecycle log or a `gate_phase`. Reuse `dependency_graph.detect_cycle` for the cycle check (its `DEPENDENCY_CYCLE` + bounded members already satisfy the error case); reuse `derive_edges` only if helpful — the `InventoryGraph` already supplies edges.

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_stdlib.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'inventory.backends.stdlib'`

- [ ] **Implement**

Create `StdlibBackend(GraphBackend)`. At construction, build forward (downstream→upstream) and reverse (upstream→downstream) adjacency dicts from `graph.edges()` over `graph.nodes()`. Implement the core set with **iterative** traversal (explicit work-stack, no recursion):
- `upstream(id)` / `downstream(id)` — direct neighbours via the two adjacency maps.
- `ancestors(id)` / `descendants(id)` — iterative BFS/DFS transitive closure, sorted.
- `ready()` — nodes whose every upstream is present-and-resolved (topological: a node with no unresolved upstreams). `blocked()` — the complement, each row naming the unsatisfied upstreams. NO phase/lifecycle gating.
- `detect_cycle()` — delegate to `dependency_graph.detect_cycle` (reuse its iterative DFS, `DEPENDENCY_CYCLE`, bounded members).
- `topological_sort()` — iterative Kahn's algorithm (upstream-first order).
- `metrics()` — `{node_count, edge_count, ready_count, blocked_count}` exactly.
Extended algos inherit the base default-raise (`BACKEND_UNSUPPORTED`).

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_stdlib.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/backends/stdlib.py extensions/data-migration/engine/tests/test_graph_backend_stdlib.py
git commit -m "feat(migration-inventory): implement stdlib graph backend core algorithm set"
```

---

### Task 4: Backend selection + test override [specialist: none]

**Charter capability:** Pluggable graph backend (rustworkx + stdlib)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 3
**Files:**
- Create: `extensions/data-migration/engine/inventory/backends/factory.py`
- Modify: `extensions/data-migration/engine/inventory/__init__.py` (re-export `select_backend`, `GraphBackend`, `BACKEND_UNSUPPORTED`)
- Modify: `extensions/data-migration/engine/inventory/backends/__init__.py` (re-export `select_backend`, `StdlibBackend`)
- Create: `extensions/data-migration/engine/tests/test_graph_backend_selection.py`
- Test: `extensions/data-migration/engine/tests/test_graph_backend_selection.py`

**Tests:** `extensions/data-migration/engine/tests/test_graph_backend_selection.py`

**Context to load:**
- `engine/inventory/backends/stdlib.py` (the default)
- `engine/inventory/backends/base.py` (the interface)
- Spec Behaviors 1, 7, 8; criteria 1, 5; Error Cases "forced backend unavailable" row

- [ ] **Write failing test**

```python
import importlib.util
from inventory.backends.factory import select_backend
from inventory.backends.stdlib import StdlibBackend
from inventory.errors import StoreError

_HAS_RUSTWORKX = importlib.util.find_spec("rustworkx") is not None

def test_auto_selects_stdlib_when_rustworkx_absent(monkeypatch):
    # Force the "not importable" path regardless of the host environment.
    monkeypatch.setattr("inventory.backends.factory._rustworkx_available", lambda: False)
    be = select_backend(_some_graph())
    assert isinstance(be, StdlibBackend)

@pytest.mark.skipif(not _HAS_RUSTWORKX, reason="rustworkx not installed")
def test_auto_selects_rustworkx_when_available():
    from inventory.backends.rustworkx_backend import RustworkxBackend
    be = select_backend(_some_graph())
    assert isinstance(be, RustworkxBackend)

def test_force_stdlib_override():
    be = select_backend(_some_graph(), force="stdlib")
    assert isinstance(be, StdlibBackend)

def test_force_rustworkx_when_unavailable_raises_named_error(monkeypatch):
    monkeypatch.setattr("inventory.backends.factory._rustworkx_available", lambda: False)
    with pytest.raises(StoreError) as exc:
        select_backend(_some_graph(), force="rustworkx")
    assert exc.value.code in {"BACKEND_UNSUPPORTED", "BACKEND_UNAVAILABLE"}  # named, no silent fallback
    assert "rustworkx" in str(exc.value)

def test_extended_algo_on_stdlib_raises_backend_unsupported():
    be = select_backend(_some_graph(), force="stdlib")
    with pytest.raises(StoreError) as exc:
        be.strongly_connected_components()
    assert exc.value.code == "BACKEND_UNSUPPORTED"
```

> The forced-unavailable error code name (`BACKEND_UNSUPPORTED` reused, or a sibling `BACKEND_UNAVAILABLE`) is the implementer's choice — the contract is a **named** error with **no silent fallback** (exit 2). Add the chosen constant to `errors.py`/`__all__` if a new one is introduced.

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_selection.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'inventory.backends.factory'`

- [ ] **Implement**

Create `factory.py` with `_rustworkx_available()` (wraps `importlib.util.find_spec("rustworkx") is not None`, isolated so tests can monkeypatch it) and `select_backend(graph, *, force=None)`: when `force` is `None`, return `RustworkxBackend` if `_rustworkx_available()` else `StdlibBackend`; when `force == "stdlib"`, always `StdlibBackend`; when `force == "rustworkx"` and unavailable, raise a **named** `StoreError` (no silent fallback). Re-export `select_backend` from both `inventory/__init__.py` and `inventory/backends/__init__.py`.

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_selection.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/backends/factory.py extensions/data-migration/engine/inventory/__init__.py extensions/data-migration/engine/inventory/backends/__init__.py extensions/data-migration/engine/tests/test_graph_backend_selection.py
git commit -m "feat(migration-inventory): add availability-based backend selection with test override"
```

---

### Task 5: rustworkx backend + extended algos (SKIP-gated) [specialist: none]

**Charter capability:** Pluggable graph backend (rustworkx + stdlib)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 4
**Files:**
- Create: `extensions/data-migration/engine/inventory/backends/rustworkx_backend.py`
- Create: `extensions/data-migration/engine/tests/test_graph_backend_rustworkx.py`
- Test: `extensions/data-migration/engine/tests/test_graph_backend_rustworkx.py`

**Tests:** `extensions/data-migration/engine/tests/test_graph_backend_rustworkx.py`

**Context to load:**
- `engine/inventory/backends/base.py` (the interface to implement)
- `engine/inventory/backends/stdlib.py` (parity reference for core-set semantics — match return shapes exactly)
- Spec Behavioral Contract (`PyDiGraph` impl + extended algos); Behaviors 2, 3; criteria 2, 4
- External: rustworkx `PyDiGraph` API — fetch current docs via context7 (`resolve-library-id` → `query-docs`) if signatures are uncertain

- [ ] **Write failing test**

```python
import importlib.util
import pytest

_HAS_RUSTWORKX = importlib.util.find_spec("rustworkx") is not None

# ENTIRE module SKIP-gated: rustworkx is NOT currently installed. Skip, never fail.
pytestmark = pytest.mark.skipif(not _HAS_RUSTWORKX, reason="rustworkx not installed")

def test_rustworkx_backend_core_set_matches_expected():
    from inventory.backends.rustworkx_backend import RustworkxBackend
    g = _g(edges={("a","b"),("b","c")}, nodes={"a","b","c"})
    be = RustworkxBackend(g)
    assert be.ancestors("a") == ["b","c"]
    assert "c" in be.ready()
    m = be.metrics()
    assert set(m) == {"node_count", "edge_count", "ready_count", "blocked_count"}

def test_rustworkx_extended_algo_returns_result_not_unsupported():
    from inventory.backends.rustworkx_backend import RustworkxBackend
    g = _g(edges={("a","b"),("b","a")}, nodes={"a","b"})  # 1 SCC of size 2
    be = RustworkxBackend(g)
    sccs = be.strongly_connected_components()  # extended algo: available on rustworkx
    assert any(len(c) == 2 for c in sccs)
```

> The module is entirely skipped when rustworkx is absent (the current state) — the implementer must NOT make the suite fail on a missing import. The extended-algo set (SCC, centrality, …) is the implementer's choice but MUST include at least the one(s) exercised in Tasks 2 and 4's `BACKEND_UNSUPPORTED` assertions, so the gating is symmetric (raises on stdlib, returns on rustworkx).

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_rustworkx.py -q`
Expected: SKIPPED (rustworkx absent) — which is the correct gated outcome. To verify the code path, the implementer may temporarily install rustworkx locally; in CI/default env the module SKIPS cleanly. (If rustworkx is present, expect FAIL — `No module named 'inventory.backends.rustworkx_backend'` — before implementation.)

- [ ] **Implement**

Create `rustworkx_backend.py`. Guard the `import rustworkx` so importing the module never errors when rustworkx is absent (e.g. import inside `__init__`/methods, or a module-level try/except that defers the failure to construction with a named error). At construction, build a `PyDiGraph` from `graph.nodes()`/`graph.edges()` (map ids ↔ node indices). Implement the nine core methods with results **identical** to `StdlibBackend` (same return shapes — the parity contract), delegating to rustworkx's native traversals (`ancestors`, `descendants`, `topological_sort`, cycle detection) where available. Override the extended-algo hooks (SCC, centrality, …) to return real results instead of raising `BACKEND_UNSUPPORTED`.

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_rustworkx.py -q`
Expected: SKIPPED when rustworkx absent (default); PASS when rustworkx installed.

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/backends/rustworkx_backend.py extensions/data-migration/engine/tests/test_graph_backend_rustworkx.py
git commit -m "feat(migration-inventory): add rustworkx graph backend with extended algorithms (skip-gated)"
```

---

### Task 6: Parity suite + fixture target [specialist: none]

**Charter capability:** Backend parity test suite
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 5
**Files:**
- Create: `extensions/data-migration/engine/tests/test_graph_backend_parity.py`
- Test: `extensions/data-migration/engine/tests/test_graph_backend_parity.py`

**Tests:** `extensions/data-migration/engine/tests/test_graph_backend_parity.py`

**Context to load:**
- `engine/tests/test_inventory_graph_fixture_target.py` (fixture-target pattern + canonical eval entity set + skip-if-absent guard)
- `engine/inventory/backends/factory.py` (`select_backend(..., force=...)` to parameterize both legs)
- Spec parity contract; Behaviors 2, 3; criteria 2, 3; Error Cases parity-mismatch row; fixture-target quality attribute
- Fixture: `fixtures/adev-migrations-eval/`

- [ ] **Write failing test**

```python
import importlib.util
import pytest
from inventory.backends.factory import select_backend

_HAS_RUSTWORKX = importlib.util.find_spec("rustworkx") is not None

# Parameterize over both backends; the rustworkx leg is SKIP-gated on availability.
_BACKENDS = [
    pytest.param("stdlib", id="stdlib"),  # MANDATORY leg — always runs
    pytest.param(
        "rustworkx", id="rustworkx",
        marks=pytest.mark.skipif(not _HAS_RUSTWORKX, reason="rustworkx not installed"),
    ),
]

@pytest.fixture(params=_BACKENDS)
def backend_for(request):
    return lambda g: select_backend(g, force=request.param)

# One shared body asserting the FULL core set; pytest runs it once per backend leg.
def test_core_set_parity(backend_for):
    g = _shared_fixture_graph()   # incl. a path drawn from adev-migrations-eval
    be = backend_for(g)
    assert be.upstream("...") == EXPECTED_UPSTREAM
    assert be.downstream("...") == EXPECTED_DOWNSTREAM
    assert be.ancestors("...") == EXPECTED_ANCESTORS
    assert be.descendants("...") == EXPECTED_DESCENDANTS
    assert sorted(be.ready()) == EXPECTED_READY
    assert _norm(be.blocked()) == EXPECTED_BLOCKED
    assert be.topological_sort() in EXPECTED_VALID_TOPO_ORDERS
    assert be.metrics() == EXPECTED_METRICS   # {node_count, edge_count, ready_count, blocked_count}

def test_cycle_detected_by_both_backends(backend_for):
    g = _cyclic_graph()
    with pytest.raises(Exception) as exc:
        backend_for(g).detect_cycle()
    assert getattr(exc.value, "code", "") == "DEPENDENCY_CYCLE"

@pytest.mark.skipif(
    not (FIXTURE_ROOT / "dbt_project").exists(),
    reason="adev-migrations-eval fixture submodule not checked out",
)
def test_parity_over_eval_fixture(backend_for):
    g = _build_graph_from_eval_fixture()   # mirror test_inventory_graph_fixture_target._seed
    be = backend_for(g)
    assert be.metrics()["node_count"] == 4
    # order_summary's ancestors = the three staging entities
    assert sorted(be.ancestors(_SUMMARY)) == sorted(_STAGING)
```

> The parity assertions compare against fixed EXPECTED values (not stdlib-vs-rustworkx live diff) so the stdlib leg alone fully pins the contract; the rustworkx leg, when present, must hit the SAME expected values (that IS the parity proof). `topological_sort` may admit multiple valid orders — assert membership in the valid-order set, or assert the partial-order invariant (every edge's upstream precedes its downstream). A parity mismatch surfaces as a normal test failure naming the divergent algorithm/input (Error Cases row).

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_parity.py -q`
Expected: FAIL — fixture/helpers not yet present (stdlib leg fails first); rustworkx leg SKIPS when absent.

- [ ] **Implement**

No production code change expected if Tasks 3 and 5 pin identical return shapes. Author the parameterized parity suite: one fixture yielding `select_backend(g, force=<leg>)`, the rustworkx leg SKIP-gated on `import rustworkx`. Cover the full core set, the cycle case (both backends raise `DEPENDENCY_CYCLE`), and a fixture-target leg over `adev-migrations-eval` (mirroring `test_inventory_graph_fixture_target.py`'s seed + skip-if-absent guard). If any return-shape mismatch surfaces, fix it in the relevant backend (Task 3/5), not by loosening the assertion.

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/ -q`
Expected: PASS (stdlib leg runs; rustworkx leg + fixture leg SKIP cleanly when absent).

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/tests/test_graph_backend_parity.py
git commit -m "test(migration-inventory): add backend parity suite over core set and eval fixture"
```

---

### Task 7: rustworkx dependency amendment + ADR (GRANTED GATE) [specialist: none]

**Charter capability:** Pluggable graph backend (rustworkx + stdlib)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `.context-index/adrs/0001-rustworkx-optional-graph-backend.md`
- Modify: `extensions/data-migration/engine/pyproject.toml`
- Modify: `.context-index/platform-context.yaml`
- Modify: `.context-index/constitution.md`
- Test: `extensions/data-migration/engine/tests/test_graph_backend_selection.py` (assert rustworkx stays OPTIONAL — never a hard runtime dependency)

**Tests:** `extensions/data-migration/engine/tests/test_graph_backend_selection.py`

> **[GRANTED GATE]** The rustworkx dependency amendment + ADR is the approval gate called out in the spec's APPROVAL GATE comment and the charter Dependencies table. Per the pipeline review verdict, **this gate is GRANTED** and is implemented here. rustworkx is added as an OPTIONAL dependency only — the stdlib path must continue to pass all gates with no third-party dependency installed (criterion 6).

**Context to load:**
- `engine/pyproject.toml` (full — mirror the PyYAML "approved exception to stdlib-first" precedent + the `[project.optional-dependencies]` block shape)
- `.context-index/platform-context.yaml` (stack section)
- `.context-index/constitution.md` (Conventions stdlib-first wording; PyYAML-exception precedent)
- `migration-inventory/charter.md` (Quality Attributes — Portability; Dependencies — rustworkx row)

- [ ] **Write failing test**

```python
# In test_graph_backend_selection.py — guard that rustworkx is OPTIONAL, not a hard dep,
# and that the optional-dependency group is declared in pyproject.
import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"

def test_rustworkx_is_optional_not_a_hard_runtime_dependency():
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    hard = data["project"]["dependencies"]
    assert not any("rustworkx" in d for d in hard), "rustworkx must NOT be a hard runtime dep"
    optional = data["project"].get("optional-dependencies", {})
    flat = [d for group in optional.values() for d in group]
    assert any("rustworkx" in d for d in flat), "rustworkx must be declared as an optional dependency"
```

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_selection.py -q -k optional`
Expected: FAIL — rustworkx not yet declared in `[project.optional-dependencies]`.

- [ ] **Implement**

1. **pyproject.toml** — add an optional group (do NOT touch hard `dependencies`):
   ```toml
   [project.optional-dependencies]
   dev = ["pytest>=8.0"]
   graph = ["rustworkx>=0.14"]
   ```
   Extend the top-of-file comment to record rustworkx as an operator-approved OPTIONAL exception to stdlib-first (mirroring the PyYAML note), emphasizing the stdlib path never requires it.
2. **platform-context.yaml** — note rustworkx in the stack as an optional acceleration dependency (the core stays stdlib-only).
3. **constitution.md** — amend the Conventions "stdlib-first with no heavy dependencies" wording and the Portability framing to record rustworkx as an approved OPTIONAL exception (never required for correctness), consistent with the existing PyYAML exception precedent.
4. **ADR `0001-rustworkx-optional-graph-backend.md`** — capture: context (graph-native algorithms at scale vs zero-compiled-dep install), decision (rustworkx OPTIONAL behind availability selection; stdlib mandatory + fully tested; parity suite enforces identical core results; extended algos gated by `BACKEND_UNSUPPORTED`), consequences (faster/richer when installed; portability preserved; one parity suite to maintain), and the trade-off + status (Accepted — gate granted).

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/tests/test_graph_backend_selection.py -q -k optional`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/pyproject.toml .context-index/platform-context.yaml .context-index/constitution.md .context-index/adrs/0001-rustworkx-optional-graph-backend.md extensions/data-migration/engine/tests/test_graph_backend_selection.py
git commit -m "docs(migration-inventory): record rustworkx optional-dependency amendment and ADR"
```

> After editing the constitution, run `/adev:sync` to propagate the amended wording to `CLAUDE.md` / `AGENTS.md` (the manifest sync targets). This is a follow-up, not part of the task's commit.

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/engine/` or with that dir on `PYTHONPATH`, matching the existing inventory test invocation). The stdlib leg + all selection/parity tests run unconditionally; the rustworkx backend module + the parity suite's rustworkx leg SKIP cleanly (rustworkx NOT installed) — never fail.
- Lint passes: `ruff check .`
- All acceptance criteria from the spec satisfied:
  - Auto-selection (rustworkx if importable else stdlib) — Task 4.
  - Parity suite passes over shared fixtures incl. `adev-migrations-eval` — Task 6.
  - Cycle detected by both backends, bounded members (`DEPENDENCY_CYCLE`) — Tasks 3, 5, 6.
  - Extended rustworkx-only algorithm raises `BACKEND_UNSUPPORTED` on stdlib — Tasks 2, 4.
  - Backend selection overridable to force stdlib — Task 4.
  - stdlib path passes all gates with no third-party dependency installed — Tasks 3, 7 (rustworkx OPTIONAL only).
  - rustworkx dependency amendment + ADR recorded before the rustworkx path merges (GRANTED gate) — Task 7.
- Constitution: the one boundary touched — adding rustworkx as a dependency — is the **GRANTED** approval gate, implemented as an OPTIONAL dependency in Task 7 (mirroring the existing operator-approved PyYAML exception). No new services; new code lives inside the existing `engine/inventory/` package; credentials referenced by name only (metadata stays opaque and unechoed); `ready`/`blocked` are purely topological with no lifecycle-log access.
