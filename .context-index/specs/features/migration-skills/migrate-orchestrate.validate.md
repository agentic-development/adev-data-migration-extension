# Validation Report: migrate-orchestrate skill

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/migration-skills/migrate-orchestrate.spec.md
> **Plan:** .context-index/specs/features/migration-skills/migrate-orchestrate.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS

Gate suite scoped to this spec's source root (`extensions/data-migration/skills/migrate-orchestrate/`), matching the sibling `migrate-bootstrap` gating. A repo-wide `pytest` run trips a known pre-existing `ImportPathMismatchError` from duplicate `tests/conftest.py` module names across the engine/bootstrap/orchestrate suites (each suite passes in isolation); pre-existing failures under `fixtures/adev-migrations-eval/` are outside this spec's source roots and are not gate failures.

- Tests (Check 1a, fast): `.venv/bin/python -m pytest -q extensions/data-migration/skills/migrate-orchestrate/` — **PASS** (68 passed in 0.17s)
- Lint (Check 1a, fast): `ruff check extensions/data-migration/skills/migrate-orchestrate/` — **PASS** (All checks passed!)
- Typecheck: N/A (no typecheck gate configured; stdlib-first Python with inline annotations)

Tier summary:
- Check 1a (fast): pytest — PASS (68 tests); ruff — PASS
- Check 1b (integration): no gates configured, skipped
- Check 1c (e2e): no gates configured, skipped

## Check 1.5: Source Manifest Verification — PASS

`adev source-manifest verify` → `PASS — source manifest matches (sha: 59506a2)`. All 14 listed files verified present and unchanged since stamping. Validator-side git-tracked check: all 14 manifest files are committed to git (no untracked/staged-only files).

## Check 1.6: Code-Side Drift Warning — PASS

`adev verify spec --check-drift` → `{"drifted": false}`. No drift flag set; source manifest matches. Non-blocking.

## Check 2: Spec Compliance — PASS

Every acceptance criterion verified by reading the actual source (`orchestrate.py`, `SKILL.md`) and the strict tests:

- Frontier read fresh each turn, single source of truth: PASS — `compute_dispatch_set` is pure over a fresh frontier with no cached carry-over (`orchestrate.py:129-183`; `test_frontier.py:35-46`).
- `next_action` resolves driver; probe-before-dispatch stamps + skips: PASS — `should_skip_for_probe` trusts `reached is True` only (`orchestrate.py:195-207`; `test_record_reread.py:26-41`).
- Dispatch by `driver_kind` (cli direct / skill·specialist subagent / pipeline macro): PASS — `plan_dispatch` routes by kind, unknown kind raises `DispatchError` (`orchestrate.py:389-440`; `test_dispatch.py:46-81`).
- Pipeline macro-expansion one sub-step/turn, resumable, route-skipped-when-absent, stamp only when `macro_next is None` AND probe holds, blocked-at on failure: PASS — `next_macro_substep` + `macro_decision` (`orchestrate.py:537-605`; `test_macro.py`).
- `unresolved` → hard-stop `DRIVER_NOT_FOUND`, never a fabricated fallback: PASS — `classify_next_action` returns `driver=None`, `error=DRIVER_NOT_FOUND` (`orchestrate.py:291-335`; `test_record_reread.py:128-141`).
- Record-by-re-read; `STAMP_MISSING` re-dispatch-once-then-block: PASS — `reconcile_after_dispatch` (`orchestrate.py:229-267`; `test_record_reread.py:49-99`).
- Credentials by env-var name only; dispatch paths validated within project root: PASS — `is_credential_reference_safe` + `validate_dispatch_path` delegating to engine `path_safety` (`orchestrate.py:490-529`; `test_dispatch.py:127-168`).
- Entity-derived values sanitized/escaped before prompt interpolation: PASS — `sanitize_for_prompt` strips control chars/backticks/braces, bounds length; hostile-input tests (`orchestrate.py:450-487`; `test_dispatch.py:89-119`).
- Phase status + edges projected to backend each turn (`StatusSink`): PASS — `project_status_descriptor` (`orchestrate.py:759-771`; fixture test exercises real `project_status`).
- Parallel dispatch up to `--max-parallel`, gated by dependency graph: PASS — `compute_dispatch_set` upstream gating + `cap_parallel` + `resolve_max_parallel` default `min(8, cores-2)` (`test_frontier.py:70-146`, `test_loop.py:62-83`).
- Loop re-invokes `--resume` only while progress AND frontier non-empty; stops with blocked report otherwise: PASS — `should_continue` + `loop_stop_report` (`orchestrate.py:617-641`; `test_loop.py:30-53`).
- `--dry-run` prints frontier + resolved drivers, dispatches nothing; `--until` stops at target phase: PASS — `dry_run_plan` (`dispatched:0`, `dry_run:true`) + `apply_until` (`orchestrate.py:673-728`; `test_loop.py:91-130`).
- Fixture-target (charter contract): PASS — `test_fixture_target.py` wires the **real** engine CLIs (`phase_ready`/`next_action`/`probe_phase`/`get_phase`/`stamp`/`project_status`) + `orchestrate.py` against the `adev-migrations-eval` fixture: advances `ingestion_pipeline:src_customers` one phase via a dispatched `cli` driver, records by re-reading `get_phase`, projects to backend, asserts idempotent re-run dispatches zero, and asserts empty-frontier → bootstrap directive.

Test integrity: assertions are strict (exact `==` on outcomes/error codes/exit-3), security-sensitive paths exercise hostile inputs (newlines/backticks/`{{ }}`, `..`/absolute/symlink escapes, token-shaped literals), and the fixture target asserts real re-read state rather than subagent claims. No loose matchers, conditional skips, or never-failing assertions found.

> **Scope-expansion sub-finding:** None. Implementation stays within the spec/plan file set (the orchestrate skill dir + a verified one-line bootstrap cross-link repair). No engine code changed.

## Check 4: Constitution Compliance — PASS

- Architecture boundaries: PASS — no phase-contract schema, `SKILL_BY_PHASE` shape, backend-adapter interface, or manifest schema changed; no engine module edited. Stays within "Autonomous" lane (adding tests/skill prose, generalized helper).
- Non-negotiable principles: PASS
  - P1 Delegation-only: helper produces descriptors only; `plan_dispatch` rejects unknown kinds; `unresolved` hard-stops with no fabricated fallback (`orchestrate.py:354-355,406-408,324-335`).
  - P2 Disk + backend the only truth: helper is pure/no-I/O over re-read CLI outputs; record-by-re-read via `reconcile_after_dispatch`; probe-before-dispatch (`orchestrate.py:18-24`).
  - P3 Backend/tooling-agnostic: no Databricks/ADF/beads/target-framework hardcoding; `project_status_descriptor(backend)` is selector-driven; macro chain consumed from engine `macro_next`, not re-derived (`orchestrate.py:551-552`).
  - P4 Credentials by name only: `is_credential_reference_safe` accepts env-var names, rejects token-shaped literals; SKILL.md states env-var-name-only (`orchestrate.py:510-529`, `SKILL.md:130-134`).
  - P5 No AI attribution: scan of the skill source finds zero `Co-Authored-By` / `Generated with` / `Author-type: ai` trailers; SKILL.md explicitly forbids injecting them (`SKILL.md:133-134`).
  - P6 Fail visibly: blocked tuples surfaced in `loop_stop_report`/`summary`; `STAMP_MISSING` blocks rather than loops; named greppable sentinels (`orchestrate.py:49-55,628-641`).
- Coding standards: PASS — snake_case Python, stdlib-only helper (no heavy deps), kebab-case skill name, SKILL.md carries `name`+`description` frontmatter, announce-at-start line, explicit Invocation Modes, Idempotency + `--dry-run` sections, structured JSON summary, named error codes with the missing/conflicting field. Path-safety validated as project-root descendant, rejecting `..`/absolute/symlink escapes.

## Check 8: Boundary Compliance — N/A

No `.context-index/governance/` directory exists → no `boundaries.yaml` rules configured. SKIP/PASS (no rules to evaluate).

## Check 9: Transition Gates — N/A

No `governance/gates.yaml` transitions configured (no governance dir) → SKIP: "No transitions configured."

## Check 11: Visual Verification — N/A

No UI files in the implementation diff (Python helper + Markdown skill only; no `*.tsx/jsx/vue/svelte/css/html` or `components/`·`pages/`·`app/**` files). SKIP — "No UI files in implementation diff — visual verification not applicable."

---

**Summary:** 6 passed (1, 1.5, 1.6, 2, 4), 3 N/A (8, 9, 11). 0 failed. No constitutional violations. The implementation satisfies all 12 spec acceptance criteria, stays within charter scope, and passes its scoped quality gates.

**Notes:**
- The unresolved-driver hard-stop exit code is the engine's authoritative `EXIT_UNRESOLVED = 3` (not the spec error table's `exit 2`). This is an intentional, operator-approved engine-reconciliation documented in both `orchestrate.py:57-62` and `SKILL.md:30-33` — not a spec-compliance failure.
- Per-check `validator_report` events emitted with `DOMAIN_CONFIG_DEGRADED` (no `governance/validate.yaml` for domain `software`); severity defaulted to warning. Expected — this repo has no governance dir; constitution gates were run directly per the validate protocol.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, 13 have been relocated by `check-set-restructure.spec.md` to `/adev:review-specs`, `/adev:hygiene` Audit Pass 20, `/adev:reconcile`, and the post-validate heuristics hook.
