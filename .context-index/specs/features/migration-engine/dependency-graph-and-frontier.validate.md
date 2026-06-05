# Validation Report: Dependency Graph and Frontier — edges, readiness gate, phase_ready / phase_blocked / phase_backlog

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/migration-engine/dependency-graph-and-frontier.spec.md
> **Plan:** .context-index/specs/features/migration-engine/dependency-graph-and-frontier.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS

No `governance/gates.yaml` and no domain gates configured; the constitution's Quality Gates apply, scoped to the engine source root (`extensions/data-migration/engine/`).

- Tests (`pytest -q`): PASS — 221 passed, 18 skipped (1.41s). The 18 skips are br/board-optional `skipif` guards, unrelated to this spec.
- Lint (`ruff check .`): PASS — "All checks passed!"
- Typecheck: N/A (stdlib-first Python engine; no typecheck gate configured).

Pre-existing failures under `fixtures/adev-migrations-eval/` are outside this spec's source roots and the engine gate scope; not gate failures (operator-confirmed). PyYAML as an engine dependency was operator-approved.

## Check 1.5: Source Manifest Verification — PASS

- `adev source-manifest verify`: PASS — source manifest matches (sha: `b007e6a`).
- Implementation-existence (git-tracked) check: all 11 manifest files are committed (commits `a4ab855`, `757ec52`, `a0de33f`, `5491614`, `567a745`, `81f53a0`). No untracked/staged-only source.

## Check 1.6: Code-Side Drift Warning — PASS

- `adev verify spec --check-drift`: `{"drifted": false}`. No drift flag set; manifest SHA matches. Non-blocking.

## Check 2: Spec Compliance — PASS

Verified by reading the actual source and test files (not plan checkboxes).

- Edge derivation `{from: downstream, to: upstream}`, deduped, global gate: PASS — `dependency_graph.py:89-103` (`derive_edges`); test `test_dependency_graph.py:159-185`.
- `phase_ready` frontier = ready + predecessor reached + every upstream ≥ gate: PASS — `dependency_graph.py:316-332` (`compute_ready`) + `_classify_entity` 246-295; tests `test_phase_ready.py:70-111`.
- `phase_blocked` classified reasons with precedence `dangling-upstream > no-driver > upstream-not-ready`: PASS — `_classify_entity` branch order 271-293, `compute_blocked` 335-372; tests `test_phase_blocked.py:67-170`.
- Terminal entities excluded from both frontier and blocked (distinct class): PASS — `_classify_entity` 267-268; tests `test_phase_ready.py:114-126`, `test_phase_blocked.py:130-146`.
- `unresolved` (exit 3) caught per-entity → `no-driver`, no process-exit propagation: PASS — `_classify_entity` 282-283, CLI exits 0; test `test_phase_blocked.py:113-127`.
- Dangling upstream (no registry entry / bad id) → bounded ≤128-char id, never dropped/aborted: PASS — `_classify_entity` 273-278 via `bound_echo`; test `test_phase_blocked.py:91-110`.
- `phase_backlog` ordered remaining chain + length: PASS — `remaining_phases` 228-243, `compute_backlog` 375-386; tests `test_phase_backlog.py:60-90`.
- `DEPENDENCY_CYCLE` (≤10 ids + `+N more`, exit 2, no partial): PASS — `detect_cycle` 120-164, `_bound_members` 111-117; tests `test_dependency_graph.py:201-234`.
- `ENTITY_SET_TOO_LARGE` before graph construction (cap 10,000, exit 2): PASS — `check_entity_cap` 74-81 called first in `_prepare` 308-309; tests `test_dependency_graph.py:141-151`.
- All three CLIs read-only / idempotent byte-identical reads: PASS — no writes; deterministic sort; tests `test_phase_ready.py:129-143`, `test_phase_backlog.py:93-108`.
- Fixture-target (`stg_*` → `order_summary`, gate hold/release, disjoint partition) over the real reference contract: PASS — `test_frontier_fixture_target.py:82-145`.
- All quality gates pass; no constitutional violations: PASS (Checks 1 and 4).

**Test integrity:** Assertions are strict exact-matches (`==`, set equality, exact `next_phase`/`remaining`/`counts`), seeded with deterministic known data; no loose matchers, no conditional skips, no never-failing assertions, no runtime-data assertions. `ENTITY_SOURCE_UNAVAILABLE` wrap asserts the raw exception text is NOT echoed (Principle 4/6).

## Cross-Repo Dependency Validation — N/A

No workspace detected and no cross-repo `depends-on` references.

## Check 4: Constitution Compliance — PASS

- Architecture boundaries: PASS — no phase-contract schema, backend-adapter interface, or manifest-schema change. Two additive named error codes (`DEPENDENCY_CYCLE`, `ENTITY_SET_TOO_LARGE`) and `ENTITY_SOURCE_UNAVAILABLE` (autonomous: generalizing/extending within the engine). No new services/tables.
- Non-negotiable principles: PASS —
  - P2 (Disk + backend are the only truth): all three views recompute from disk each call; idempotent byte-identical reads; no persisted frontier state.
  - P3 (Backend-/tooling-agnostic by contract): entities/edges read only through `EntitySource`; no vendor hardcoded.
  - P1 (Delegation-only, never invents a fallback): a per-entity `unresolved` becomes `no-driver`, never fabricated.
  - P6 (Fail visibly, never silently): dangling upstreams and no-driver are counted, listed sets; hard faults fail fast exit 2; bounded echo prevents leak/truncation.
  - P4 (Credentials by name only): raw exception text never echoed; only bounded entity/phase identifiers surfaced.
- Coding standards: PASS — snake_case Python; argv CLIs with structured JSON on stdout; stdlib-first; path safety reused (`PathEscape` via `load_contract`); single-writer (read-only views write nothing).

## Check 8: Boundary Compliance — N/A

No `governance/` directory configured.

## Check 9: Transition Gates — N/A

No `governance/gates.yaml`; no transitions configured.

## Check 11: Visual Verification — N/A

No UI files in the implementation diff (CLI/library capability; spec "Visual Expectations: Not applicable").

---

**Summary:** 5 checks passed (1, 1.5, 1.6, 2, 4), 3 N/A (8, 9, 11). All dispatched checks green. The implementation satisfies every acceptance criterion, stays within charter scope, respects the constitution, and passes all quality gates.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, and 13 have been relocated by `check-set-restructure.spec.md` to `/adev:review-specs`, `/adev:hygiene` Audit Pass 20, `/adev:reconcile`, and the post-validate heuristic-extraction hook.
