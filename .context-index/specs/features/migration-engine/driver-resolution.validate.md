# Validation Report: Driver Resolution — next_action

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/migration-engine/driver-resolution.spec.md
> **Plan:** .context-index/specs/features/migration-engine/driver-resolution.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS
- Tests: PASS — `pytest -q` (run from `extensions/data-migration/engine/`, repo-root `.venv` Python 3.11, PyYAML 6.0.3): **184 passed, 18 skipped** in 1.32s. The 18 skips are br/board-optional `skipif` guards (expected).
- Lint: PASS — `ruff check .` (via uvx) from the engine source root: "All checks passed!"
- Typecheck: N/A — stdlib-first engine; no type-check gate in the constitution.

Constitution Quality Gates are authoritative (no `governance/gates.yaml`). Both gates scoped to the engine source root `extensions/data-migration/engine/`. Pre-existing failing tests under `fixtures/adev-migrations-eval/` are outside this spec's source roots and are not gate failures.

## Check 1.5: Source Manifest Verification — PASS
- `adev source-manifest verify`: PASS — source manifest matches (sha: 2704838).
- All four manifest files committed to git (verified via `git log --oneline -1`): `lifecycle_errors.py` (8bce6fe), `next_action.py` (a5b798e), `test_next_action.py` (9b42ac1), `test_next_action_fixture_target.py` (17e0373).

## Check 1.6: Code-Side Drift — PASS (non-blocking)
- `adev verify spec --check-drift`: `{"drifted":false}`. No drift flag set.

## Check 2: Spec Compliance — PASS
All 10 acceptance criteria verified against actual source reads:
- Tagged-union with `entity` in every variant + `status` discriminator: PASS — `next_action.py:224-262` (terminal/unresolved/ready all carry `entity` + `status`).
- `ready` carries `{current_phase, next_phase, driver, driver_kind, command}` with documented `{name→driver, kind→driver_kind}` rename: PASS — `next_action.py:247-257`.
- `pipeline` ready result carries `macro_next` (first un-done step of the fixed chain, or `null`): PASS — `next_action.py:258-261`, `compute_macro_next` at `165-192`; `MACRO_CHAIN` at `67`. Tested `test_next_action.py:211-234`.
- `P_UNKNOWN` → first enum phase: PASS — `next_action.py:92-93`; tested `:416-423`.
- Terminal phase → `status:terminal`, `next_phase:null`, exit 0: PASS — `next_action.py:223-230`; tested `:321-332`.
- Unbound `(entity_type, next_phase)` → `status:unresolved`, exit 3, no fabricated driver: PASS — `next_action.py:232-245`, `resolve_driver` never fabricates (`:108-118`); tested `:335-355`.
- `{slug}`/`{entity_type}` charset+length validation before substitution; `{entity}` = `<entity_type>:<slug>`; positional argv substitution: PASS — `validate_entity_parts` (`:121-142`, length-before-charset), `substitute_command` (`:145-162`, positional `.replace`, never joined); tested `:125-179`.
- `command` mandated `shell=False`; same obligation stated for `probe_phase`: PASS — module docstring `next_action.py:15-21`; `substitute_command` docstring `:152-154`.
- Fresh reads every call, byte-identical idempotency: PASS — `last_transition` read fresh `:219`; idempotency regression test `test_next_action.py:426-441`.
- Fixture-target over `transformation_pipeline:order_summary` returns contract's expected driver+kind: PASS — `test_next_action_fixture_target.py:42-65` asserts `generate_target`/`skill` and exact substituted command `["migrate","generate","dbt",<entity>,<slug>]`, matching the real contract `migration-phases.yaml:60-64`.

Test integrity: assertions are strict exact-value (`toEqual`-style) over deterministic seed data; no loose matchers, conditional skips, or always-pass assertions. The `INVALID_ENTITY_ID` test (`:358-365`) asserts no result JSON is emitted on the error path.

## Cross-Repo Dependency Validation — N/A
No workspace detected; no cross-repo `depends-on` references.

## Check 4: Constitution Compliance — PASS
- Architecture boundaries: PASS — no phase-contract schema change, no backend-adapter interface change, no manifest-schema break. PyYAML as an engine dependency was operator-approved (not flagged).
- Non-negotiable principles: PASS — Principle 1 (delegation-only, never invents a fallback: `resolve_driver` returns `None` → hard-stop exit 3, `:232-245`); Principle 2 (disk is truth, fresh read each call, no cached state); Principle 3 (backend/tooling-agnostic — vendor-neutral driver kinds); Principle 4 + SEC-DR-1 (charset-validated parts, bounded echo via `bound_echo`, `shell=False` mandate); Principle 5 (no AI-attribution trailers in commits); Principle 6 (fail visibly — unresolved tuple named on stderr, `:241-244`).
- Coding standards: PASS — snake_case Python, named error codes with explicit exit codes, argv-style CLI flags, read-only command documents absence of `--dry-run`, path-safety delegated to the contract loader (`PathEscape`).

## Check 8: Boundary Compliance — N/A
No `governance/` directory configured.

## Check 9: Transition Gates — N/A
No `governance/gates.yaml` — no transitions configured.

## Check 11: Visual Verification — N/A
No UI files in the implementation diff (Python CLI/library capability). Spec Visual Expectations: "Not applicable."

---

**Summary:** 5 passed (1, 1.5, 1.6, 2, 4), 0 failed, 4 N/A/skipped (8, 9, 11, cross-repo). The implementation satisfies every acceptance criterion, stays within charter scope, respects the constitution, and passes all quality gates.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, and 13 have been relocated by `check-set-restructure.spec.md` to `/adev:review-specs`, `/adev:hygiene` Audit Pass 20, `/adev:reconcile`, and the post-validate heuristic-extraction hook.
