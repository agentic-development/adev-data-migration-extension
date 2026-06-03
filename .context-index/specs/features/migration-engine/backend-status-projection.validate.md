# Validation Report: Backend Status Projection

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/migration-engine/backend-status-projection.spec.md
> **Plan:** .context-index/specs/features/migration-engine/backend-status-projection.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS

Sourced directly from the constitution's Quality Gates (no `.context-index/governance/` directory exists; gates run scoped to the engine source root per the constitution).

- Tests: PASS — `pytest -q extensions/data-migration/engine/` → **243 passed, 18 skipped** (1.89s). The 18 skips are br/board-optional `skipif` guards, expected.
- Lint: PASS — `ruff check extensions/data-migration/engine/` → "All checks passed!"
- Typecheck: N/A (no typecheck gate configured for the stdlib-first Python engine).

## Check 1.5: Source Manifest Verification — PASS

`adev source-manifest verify` → `Check 1.5: PASS — source manifest matches (sha: 0f3de65)`. All five manifest files committed to git (verified via `git log -1 -- <file>`: commits 2845680, 3aeb3ee, a57bb5f).

## Check 1.6: Code-Side Drift Warning — PASS

`adev verify spec --check-drift` → `{"drifted":false,...}`. No drift.

## Check 2: Spec Compliance — PASS

Every acceptance criterion verified against source files read this session.

- **AC1 — status mapping (done/in-progress/blocked):** PASS. `backend_projection.py:103-136` `derive_desired_status` maps blocked→`PhaseState.BLOCKED`, else probe-reached→`DONE` else `IN_PROGRESS`. Tests `test_status_done_when_phase_reached`, `test_status_in_progress_when_not_reached` (test_backend_projection.py:104-135) assert exact `(phase, state)` on `call_log`.
- **AC2 — every phase_blocked reason verbatim + bounded ids:** PASS. `_blocked_reason_for` (backend_projection.py:87-100) maps all three reasons (`dangling-upstream`/`no-driver`/`upstream-not-ready`) to enumerated `BlockedReason.*.value` passed verbatim via `set_blocked_reason` (line 203). Ids validated via `validate_entity_id` (≤128, line 125). Tests `test_blocked_maps_*_verbatim` cover all three; `test_clear_blocker_on_next_projection` proves clearing; `test_entity_ids_validated_and_bounded` proves the bound.
- **AC3 — sync_edges topology only:** PASS. `derive_desired_edges` (line 139-146) returns `{from,to}` `DependencyEdge`; `required_upstream_phase` dropped. `test_sync_edges_topology_only` asserts `vars(e).keys() == {"from_","to"}`.
- **AC4 — edges converge (add + remove):** PASS. `project_edges` (line 214-229) calls `sync_edges(desired)` when sets differ. `test_edges_converge_add_and_remove` seeds a stale + bogus edge, asserts final `be.edges()` equals the derived set.
- **AC5 — idempotent no-op:** PASS. `project_status_for` skips entities whose `(phase,state,reason)` already matches (line 197); `project_edges` skips when sets equal (line 221). `test_second_run_is_noop` and `test_changed_entity_only_mutates_that_entity` assert zero/scoped mutations on the `call_log` delta.
- **AC6 — single writer:** PASS. Only `upsert_status`/`set_blocked_reason`/`sync_edges` are issued; no other backend mutation in `backend_projection.py` or `project_status.py`. Read path uses `EntitySource.list_entities()` only.
- **AC7 — StatusSink error surfaced, never swallowed, no raw message:** PASS. Both `project_status_for` and `project_edges` wrap non-`BackendError` exceptions as `BackendError(BACKEND_PROJECTION_ERROR, <key>)` (lines 207-210, 227-228), key routed through `bound_echo`. `test_backend_projection_error_exit_2` injects a sink raising `"psycopg2: password=hunter2..."` and asserts exit 2, prefix `BACKEND_PROJECTION_ERROR:`, and that `hunter2`/`password`/`psycopg2` are NOT echoed.
- **AC8 — fixture-target (adev-migrations-eval, order_summary blocked on staging):** PASS. `test_projection_fixture_target.py` projects the three-staging-+-order_summary eval set against the real reference contract (`default_required_upstream_phase: VERIFY`), asserts the concrete `upsert_status`/`set_blocked_reason`(upstream-not-ready)/`sync_edges` calls (test_fixture_projection_calls), and a no-op re-run (test_fixture_projection_rerun_noop).
- **AC9 — quality gates pass, no constitutional violations:** PASS (Checks 1 + 4).

Test integrity: assertions are strict (`toEqual`-equivalent on `call_log` payloads, exact state/reason values, set equality on edges). No loose matchers, conditional skips, or always-true assertions. Error-redaction test asserts on deterministic seeded data. No anti-patterns found.

## Cross-Repo Dependency Validation — N/A

No workspace detected; no cross-repo `depends-on` references.

## Check 4: Constitution Compliance — PASS

- Architecture boundaries: PASS. No phase-contract schema change, no new backend-adapter interface, no manifest-schema break. The `StatusSink` role, enums, and error codes pre-existed (plan "Modify: none"). Autonomous-zone work only (added a library + CLI + tests).
- Non-negotiable principles: PASS.
  - **P2 (disk+backend truth / idempotency, single writer):** desired view recomputed from disk every call; this is the sole backend writer; no-op on unchanged.
  - **P3 (backend-agnostic):** all writes via `StatusSink`; backend resolved via `resolve_backend`; no concrete backend named.
  - **P4 (credentials by name only):** `bound_echo` + the redaction test guarantee no raw sink message/credential is surfaced.
  - **P6 (fail visibly):** every blocked reason projected, never dropped; sink failure → one named error + exit 2.
- Coding standards: PASS. snake_case Python; CLI is argv-style with `--dry-run` writing nothing (verified by `test_dry_run_writes_nothing`) and a JSON summary on stdout; stdlib-first (`argparse`/`json`/`subprocess`); `subprocess.run(shell=False)`; path safety via `load_contract` (`PathEscape`, tested).

## Check 8: Boundary Compliance — N/A

No `.context-index/governance/` directory configured.

## Check 9: Transition Gates — N/A

No `governance/gates.yaml` transitions configured.

## Check 11: Visual Verification — N/A

No UI files in the implementation diff (CLI/library only; spec Visual Expectations: "Not applicable"). SKIP per Case A.

---

**Summary:** 6 passed (1, 1.5, 1.6, 2, 4), 3 N/A (8, 9, 11). No failures. All acceptance criteria satisfied, constitution respected, quality gates green.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, and 13 have been relocated by `check-set-restructure.spec.md` to `/adev:review-specs`, `/adev:hygiene`, `/adev:reconcile`, and the post-validate heuristic-extraction hook.
