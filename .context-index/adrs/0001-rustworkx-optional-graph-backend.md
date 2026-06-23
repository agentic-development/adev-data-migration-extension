# ADR 0001: rustworkx as an optional graph-backend acceleration

- **Status:** Accepted (dependency-amendment approval gate GRANTED)
- **Date:** 2026-06-23
- **Spec:** `.context-index/specs/features/migration-inventory/pluggable-graph-backend.spec.md`
- **Charter:** `.context-index/specs/features/migration-inventory/charter.md`

## Context

The inventory layer needs a core graph-algorithm set — `upstream`, `downstream`,
`ancestors`, `descendants`, `ready`, `blocked`, `detect_cycle`, `topological_sort`,
`metrics` — over the typed-node `InventoryGraph`, plus richer graph-native algorithms
(strongly connected components, centrality) for analysis at scale.

Two forces are in tension:

1. **Portability / stdlib-first (constitution Coding Standards, Principle 3).** The
   extension must install with **zero compiled dependencies** so any consumer can adopt
   the capability from scratch. A hard dependency on a Rust-backed wheel would break
   that promise on locked-down or exotic platforms.
2. **Performance and capability.** A Rust-backed graph library (rustworkx) offers
   faster traversal on large graphs and graph-native algorithms (SCC, centrality) that
   are tedious and slow to reimplement correctly in pure Python.

PyYAML already sets the precedent of an operator-approved exception to stdlib-first —
but as a *hard* runtime dependency justified by a correctness requirement (safe
phase-contract parsing). rustworkx is different: it is acceleration, not correctness.

## Decision

Adopt rustworkx as an **optional** dependency behind one internal `GraphBackend`
interface with two implementations:

- A **mandatory stdlib backend** implementing the full core algorithm set over plain
  adjacency dicts with iterative (non-recursive) traversal, reusing
  `dependency_graph.py`'s plain topological helpers (`derive_edges`/`detect_cycle`).
  This backend is fully tested and carries the contract on its own.
- An **optional rustworkx backend** over a `PyDiGraph`, implementing the same core set
  with **identical results** (the parity contract) plus extended graph-native
  algorithms.

A `select_backend()` factory returns the rustworkx backend when `import rustworkx`
succeeds, else the stdlib backend; selection is overridable for tests. Extended
(rustworkx-only) algorithms raise `BACKEND_UNSUPPORTED` on the stdlib backend (fail
visibly, Principle 6). A forced-but-unavailable backend raises `BACKEND_UNAVAILABLE`
with no silent fallback (Principle 1).

rustworkx is declared **only** under `[project.optional-dependencies]` (the `graph`
extra) in `extensions/data-migration/engine/pyproject.toml` — never in the hard
`dependencies` list. The constitution's stdlib-first wording and the platform-context
stack section are amended to record this optional exception.

A single shared **parity suite** (parameterized over both backends, the rustworkx leg
SKIP-gated on `import rustworkx`) asserts the two backends return identical results for
the core set over shared fixtures including the canonical `adev-migrations-eval` graph.

## Consequences

**Positive**

- Portability preserved: the engine installs and passes every gate with zero compiled
  dependencies; the stdlib path is the default and is fully tested.
- Power users who `pip install 'data-migration-engine[graph]'` get faster traversal and
  the extended graph-native algorithms automatically (availability-based selection).
- Fail-visibly semantics: unsupported algorithms and unavailable forced backends raise
  named errors (exit 2), never wrong/empty answers or silent fallbacks.

**Negative / trade-offs**

- Two implementations of the core set must be kept in lock-step — mitigated by the
  shared parity suite that pins fixed expected values for both legs.
- CI environments without rustworkx exercise only the stdlib leg of the parity suite
  (the rustworkx leg skips cleanly); full parity is verified wherever rustworkx is
  installed.

## Alternatives considered

- **rustworkx as a hard dependency.** Rejected: breaks the zero-compiled-dependency
  install promise and the Portability quality attribute.
- **Pure-stdlib only (no rustworkx).** Rejected: forfeits graph-native algorithms and
  the performance headroom power users need at scale.
- **networkx instead of rustworkx.** Rejected: pure-Python networkx adds a heavy
  dependency without the Rust performance benefit that justifies the exception.
