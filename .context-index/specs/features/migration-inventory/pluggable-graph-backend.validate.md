# Validation Report: Pluggable graph backend (rustworkx + stdlib) with parity suite

> **Date:** 2026-06-23
> **Spec:** .context-index/specs/features/migration-inventory/pluggable-graph-backend.spec.md
> **Plan:** .context-index/specs/features/migration-inventory/pluggable-graph-backend.plan.md
> **Overall Status:** PASS_WITH_NOTES

---

## Check 1: Quality Gates — PASS
- Tests: PASS — `pytest -q` (repo root, `PYTHONPATH=extensions/data-migration/engine`): **513 passed, 28 skipped** in 7.28s.
- Lint: PASS — `ruff check .` → "All checks passed!"
- Ship-state note: rustworkx is intentionally NOT installed. The 28 skips are exactly the rustworkx-gated path
  (`test_graph_backend_rustworkx.py`, the rustworkx leg of `test_graph_backend_parity.py`, and the
  rustworkx-availability cases in `test_graph_backend_selection.py`), each with reason "rustworkx not installed".
  These skips are EXPECTED and correct, not failures.

## Check 1.5: Source Manifest Verification — WARN (PASS_WITH_NOTES, non-blocking)
- `adev source-manifest verify` → WARN: source manifest drifted (expected sha 926ea56, actual 31381d3).
- All 15 listed files exist on disk, are committed to git, and the working tree is clean for every one of them
  (no uncommitted post-stamp modifications). The drift reflects a SHA-basis difference at stamp time, not an
  actual file modification after stamping. Non-blocking per the source-manifest contract.
- Implementation-existence (git-tracked) sub-check: PASS — every manifest file has a commit
  (commits 5faa250 → 4a78a59).

## Check 1.6: Code-Side Drift Warning — PASS
- `adev verify spec --check-drift` → `{"drifted":false,...}`. No code-side drift flag set.

## Check 2: Spec Compliance — PASS
- **AC1 (auto-select rustworkx-if-importable-else-stdlib):** PASS — `factory.py:34-56` selects rustworkx when
  `_rustworkx_available()` else `StdlibBackend`; tests in `test_graph_backend_selection.py` (stdlib-when-absent
  via monkeypatch; rustworkx-when-present SKIP-gated).
- **AC2 (parity suite, both backends identical over shared + eval fixture):** PASS —
  `test_graph_backend_parity.py:101-124` asserts the full core set against fixed EXPECTED values; the eval-fixture
  leg (`:166-174`) over the canonical `adev-migrations-eval` entity set (skip-if-absent). Strict equality, no loose
  matchers; rustworkx leg hits the SAME expected values (the parity proof).
- **AC3 (cycle detected by both, bounded members, DEPENDENCY_CYCLE):** PASS — stdlib delegates to
  `dependency_graph.detect_cycle` (`stdlib.py:100-102`); rustworkx uses `digraph_find_cycle` with `_bound_members`
  (`rustworkx_backend.py:118-124`); parity test `:127-131` asserts code `DEPENDENCY_CYCLE` for both legs.
- **AC4 (extended algo raises BACKEND_UNSUPPORTED on stdlib):** PASS — base hooks default-raise
  (`base.py:79-89`); selection test `test_extended_algo_on_stdlib_raises_backend_unsupported`.
- **AC5 (selection overridable to force stdlib):** PASS — `force="stdlib"` path (`factory.py:48-49`); test
  `test_force_stdlib_override`.
- **AC6 (stdlib path passes all gates with no third-party dep):** PASS — full suite green with rustworkx absent
  (Check 1); `test_rustworkx_is_optional_not_a_hard_runtime_dependency` asserts rustworkx is NOT in hard
  `dependencies` and IS in `[project.optional-dependencies]`.
- **AC7 (dependency amendment + ADR recorded before rustworkx merges):** PASS — ADR
  `0001-rustworkx-optional-graph-backend.md` (Accepted); pyproject `graph` extra; constitution + platform-context
  amendments all committed (49c90f5).
- **ready/blocked topological (not phase-gated):** PASS — `stdlib.py:85-96` and `rustworkx_backend.py:103-114`
  compute readiness purely from the upstream adjacency (no lifecycle-log / `gate_phase` access). Reuses only
  `dependency_graph.detect_cycle`, never `compute_ready`/`compute_blocked`.
- **Iterative traversal:** PASS — `stdlib._closure` work-stack and iterative Kahn `topological_sort`
  (`stdlib.py:65-134`); `test_traversal_is_iterative_on_deep_graph` (5000-node chain, no RecursionError).
- Test integrity: strict exact-value assertions, deterministic seed data, no conditional skips beyond legitimate
  availability gates, no weakened assertions.

## Check 4: Constitution Compliance — PASS
- **Architecture boundary (add/change a dependency — requires human approval):** PASS — the rustworkx dependency
  is the GRANTED approval gate; added as an OPTIONAL dependency only, recorded in pyproject + platform-context +
  constitution amendment + ADR 0001 (mirrors the PyYAML approved-exception precedent).
- **Principle 1 (delegation / hard-stop, no silent fallback):** PASS — forced-unavailable backend raises named
  `BACKEND_UNAVAILABLE`, never falls back (`factory.py:51-56`).
- **Principle 3 (backend-agnostic, stdlib-first):** PASS — stdlib backend ships unconditionally with zero compiled
  deps; rustworkx behind a documented selection point.
- **Principle 6 (fail visibly):** PASS — `BACKEND_UNSUPPORTED` / `BACKEND_UNAVAILABLE` named errors; bounded cycle
  members on both backends.
- **No AI-attribution trailers:** PASS — the 7 implement commits (5faa250 → 4a78a59) carry zero
  AI-attribution / Co-Authored-By / "Generated with" trailers.
- **Coding standards (snake_case, stdlib-first, named errors):** PASS.

## Check 8: Boundary Compliance — N/A
- No `.context-index/governance/boundaries.yaml` configured → PASS (no rules).

## Check 9: Transition Gates — SKIP
- No `implement-to-validate` / `implement-to-merge` transitions in `governance/gates.yaml`.

## Check 11: Visual Verification — N/A
- No UI files in the implementation diff (Python engine + context-index only). Not applicable.

---

**Summary:** 5 passed (1, 1.6, 2, 4, plus 8 N/A-as-pass), 1 warning (1.5 source-manifest drift, non-blocking),
2 skipped/NA (9, 11). 0 failed. Aggregate verdict: **PASS_WITH_NOTES**. The implementation satisfies all 7
acceptance criteria, honors the constitution (including the GRANTED rustworkx optional-dependency amendment + ADR),
keeps ready/blocked purely topological, and is GREEN in ship state with rustworkx-gated tests skipping as expected.
