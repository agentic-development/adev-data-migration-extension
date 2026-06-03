# Architecture Review: dependency-graph-and-frontier

> **Date:** 2026-06-03 · **Verdict:** PASS (rev 2 re-review)
> **last-reviewed-revision:** 2
> **file-sha:** d34824ede6ae7b35d9cdf8f22b7cbc84dac94fc8818a9a3a51273cac649877d4

## History
- **rev 1:** BLOCK — SA-5/CON-6 (`required_upstream_phase` "overridable per edge" unrepresentable in contract/EntitySource); CON-4 (`*_UNAVAILABLE` error-name asymmetry).
- **rev 2:** revised to global `default_required_upstream_phase` only (per-edge override deferred); `ENTITY_SOURCE_UNAVAILABLE` ↔ `STATUS_SINK_UNAVAILABLE` aligned; `terminal` removed from blocked reasons (separate partition); per-entity `unresolved` caught as `no-driver` (no exit propagation); `{from,to}` edge shape stated; `ENTITY_SET_TOO_LARGE` + bounded `DEPENDENCY_CYCLE` list; bounded dangling-upstream id echo.

## rev 2 re-review (3 dimensions)
structural-architect **PASS**, security-reviewer **PASS**, consistency-analyzer **PASS** — both blockers resolved, no regressions, error-code taxonomy collision-free across the suite.

> Advisory (non-blocking): the charter's `DependencyEdge` Domain-Model row still lists a per-edge `required_upstream_phase` — v1-aspirational only; no consumed contract carries it. Worth aligning the charter row in a future pass.

**Verdict: PASS.** Ready for `/adev:plan`.
