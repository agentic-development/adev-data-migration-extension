---
charter: migration-inventory
status: validated
kind: behavioral
milestone: v1
created: 2026-06-23
updated: 2026-06-23
revision: 2
charter-revision: 2
source-manifest:
  sha: "926ea56"
  files:
    - .context-index/adrs/0001-rustworkx-optional-graph-backend.md
    - .context-index/constitution.md
    - .context-index/platform-context.yaml
    - extensions/data-migration/engine/inventory/__init__.py
    - extensions/data-migration/engine/inventory/backends/__init__.py
    - extensions/data-migration/engine/inventory/backends/base.py
    - extensions/data-migration/engine/inventory/backends/factory.py
    - extensions/data-migration/engine/inventory/backends/rustworkx_backend.py
    - extensions/data-migration/engine/inventory/backends/stdlib.py
    - extensions/data-migration/engine/inventory/errors.py
    - extensions/data-migration/engine/pyproject.toml
    - extensions/data-migration/engine/tests/test_graph_backend_parity.py
    - extensions/data-migration/engine/tests/test_graph_backend_rustworkx.py
    - extensions/data-migration/engine/tests/test_graph_backend_selection.py
    - extensions/data-migration/engine/tests/test_graph_backend_stdlib.py
  computed-at: "2026-06-23T00:00:00.000Z"
drift_detected: true
---

# Live Spec: Pluggable graph backend (rustworkx + stdlib) with parity suite

<!-- APPROVAL GATE: the rustworkx backend depends on adding rustworkx to the dependency-exception
     list (constitution stdlib-first + Portability amendment, pyproject.toml, platform-context.yaml)
     plus an ADR. The STDLIB backend ships unconditionally and is not gated. The rustworkx path
     must not land until the amendment is approved. -->

Provides graph algorithms behind one internal interface with two implementations: a **stdlib**
backend (reusing `engine/dependency_graph.py`) and a **rustworkx** backend (Rust-backed,
graph-native algorithms). The active backend is selected by availability — rustworkx when
installed, stdlib otherwise — so the extension installs with zero compiled dependencies while
power users get faster, richer algorithms. A single shared test suite asserts the two backends
return identical results for the core algorithm set (the parity contract).

## Behavioral Contract

The backend interface exposes a core algorithm set — `upstream`, `downstream`, `ancestors`,
`descendants`, `ready`, `blocked`, `detect_cycle`, `topological_sort`, `metrics` — with
identical signatures and identical results across both implementations. The stdlib backend
implements the core set over adjacency dicts; the rustworkx backend implements it over a
`PyDiGraph`.

**`ready`/`blocked` here are *topological*, not phase-gated.** `ready` = nodes whose every
upstream is present and resolved in the graph; `blocked` = the complement, with the
unsatisfied upstreams named. This reuses only `dependency_graph.py`'s `derive_edges`,
`detect_cycle`, and traversal helpers — **not** the engine's phase-gated `compute_ready` /
`compute_blocked`, which require lifecycle-log + `gate_phase` state the inventory layer does
not own (and explicitly disclaims, per the charter). A *phase-aware* frontier remains
`migration-engine`'s responsibility; sourcing it from the inventory store is the charter's
**engine-read-realignment approval gate** and is out of scope for this set. `metrics` returns
the shape pinned in `inventory-read-cli` (`{node_count, edge_count, ready_count,
blocked_count}`); parity is asserted against that shape. Inventory algorithms emit only exit
`0`/`2` — the engine's `1` (probe-negative) and `3` (unresolved) codes do not arise here.

Extended graph-native algorithms (e.g. SCC, centrality) are exposed **only** when
the rustworkx backend is active; calling them on stdlib raises `BACKEND_UNSUPPORTED` (fail
visibly). Selection is overridable for testing (force stdlib). The active backend never changes
results for the core set — only performance and the availability of extended algorithms.

## System Constitution Reference

- **Principle 3 / stdlib-first.** The stdlib path keeps the extension installable with zero
  compiled deps; rustworkx is optional acceleration, gated behind the dependency amendment.
- **Principle 6 — Fail visibly.** Cycles report bounded members; extended algorithms unavailable
  on stdlib raise `BACKEND_UNSUPPORTED` rather than returning a wrong/empty answer.
- **Portability quality attribute.** rustworkx is never required for correctness.

## Actionable Task Map

| Task | Description | Complexity |
|------|-------------|------------|
| Backend interface | Core algorithm method surface | S |
| stdlib backend | Wrap/extend `dependency_graph.py` for the core set | M |
| rustworkx backend | `PyDiGraph`-based implementation of the core set + extended algos | M |
| Selection + override | Auto-select by availability; env/flag override for tests | S |
| Parity suite | One suite parameterized over both backends asserting identical core results | M |
| Extended-algo gating | `BACKEND_UNSUPPORTED` on stdlib for rustworkx-only algorithms | S |
| Dependency amendment | rustworkx → pyproject/platform-context/constitution + ADR (gate) | S |

## Visual Expectations

None.

## Acceptance Criteria

- [ ] With rustworkx installed, the rustworkx backend is selected; without it, the stdlib backend.
- [ ] The parity suite passes: both backends return identical results for the full core set over
      shared fixtures (including the `adev-migrations-eval` graph).
- [ ] A cycle is detected by both backends and reported with bounded members (`DEPENDENCY_CYCLE`).
- [ ] An extended (rustworkx-only) algorithm raises `BACKEND_UNSUPPORTED` on the stdlib backend.
- [ ] Backend selection is overridable to force stdlib in tests.
- [ ] The stdlib path passes all gates with no third-party dependency installed.
- [ ] rustworkx dependency amendment + ADR recorded before the rustworkx path merges (gate).

## Preconditions

- The typed-node graph (nodes + edges) is available to run algorithms against.
- For the rustworkx path: the dependency amendment gate is approved.

## Behaviors

- **When** rustworkx is importable, **then** the rustworkx backend is selected; **when** it is
  not, **then** the stdlib backend is selected (graceful fallback).
- **When** the same graph is queried via both backends for any core algorithm, **then** the
  results are identical (parity contract).
- **When** a core algorithm (`upstream`/`downstream`/`ancestors`/`descendants`/`ready`/`blocked`/
  `topological_sort`) runs, **then** it returns the same structured result regardless of backend.
- **When** `ready`/`blocked` are computed, **then** they use a purely topological rule
  (all-upstreams-resolved) with **no** phase/lifecycle gating — they never read the lifecycle
  log or a `gate_phase`.
- **When** a deep or wide graph is traversed, **then** the stdlib backend uses iterative
  (non-recursive) traversal so an adversarial JSONL cannot exhaust the Python stack.
- **When** the graph contains a cycle, **then** both backends report `DEPENDENCY_CYCLE` with a
  bounded member list.
- **When** an extended rustworkx-only algorithm is called on the stdlib backend, **then** it
  raises `BACKEND_UNSUPPORTED` naming the algorithm.
- **When** the backend is force-overridden (test flag), **then** the selected backend is used
  regardless of rustworkx availability.

## Postconditions

- The active backend is deterministic given the environment + override.
- Core-set results are backend-independent; extended algorithms are available iff rustworkx active.

## Error Cases

| Condition | Expected behavior | Exit code |
|-----------|-------------------|-----------|
| Graph contains a cycle | `DEPENDENCY_CYCLE` with bounded members | 2 |
| Extended algorithm on stdlib backend | `BACKEND_UNSUPPORTED` naming the algorithm | 2 |
| Forced backend unavailable (e.g. force rustworkx, not installed) | named error; no silent fallback | 2 |
| Parity mismatch between backends | parity test failure naming the divergent algorithm/input | 2 |
