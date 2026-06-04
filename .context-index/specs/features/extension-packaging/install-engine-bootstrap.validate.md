# Validation Report: install-engine.sh Bootstrap + Install Docs

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/extension-packaging/install-engine-bootstrap.spec.md
> **Plan:** .context-index/specs/features/extension-packaging/install-engine-bootstrap.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS

Scoped to this spec's source root (`extensions/data-migration/`) per the documented pre-existing repo-wide `ImportPathMismatchError` (duplicate `tests/conftest.py` names) and the pre-existing fixture-internal failures under `fixtures/adev-migrations-eval/` — both outside this spec's source roots and not gate failures. Each suite passes in isolation.

- Tests (spec file): `pytest -q extensions/data-migration/tests/test_install_engine.py` — **PASS** (11 passed, 4.27s)
- Tests (extension suite): `pytest -q extensions/data-migration/tests/` — **PASS** (18 passed, 4.33s)
- Lint: `ruff check extensions/data-migration/` — **PASS** (All checks passed!)
- Shellcheck (advisory): not installed — skipped (advisory gate, non-blocking)

Fixture-target tests confirmed genuinely executed (not skipped):
`test_fixture_target_bootstrap_and_noop_rerun` PASSED, `test_fixture_target_engine_is_runnable` PASSED.

## Check 1.5: Source Manifest Verification — PASS

`adev source-manifest verify` → `Check 1.5: PASS — source manifest matches (sha: e746d3c)`.
All three manifest files are committed to git:
- `extensions/data-migration/README.md` (a304e3b)
- `extensions/data-migration/bin/install-engine.sh` (a383adb)
- `extensions/data-migration/tests/test_install_engine.py` (a304e3b)

## Check 1.6: Code-Side Drift Warning — PASS (non-blocking)

`adev verify spec --check-drift` → `{"drifted":false}`. Source-manifest fallback also matches. No drift.

## Check 2: Spec Compliance — PASS

Each acceptance criterion verified against actual file reads of `install-engine.sh`, `test_install_engine.py`, and `README.md`.

- **AC1 — copies engine + helpers + contract into `<consumer>/.context-index/scripts/`:** PASS.
  `install-engine.sh:130-166` copies `engine/` (via `copy_tree`, excluding `__pycache__`/`.pytest_cache`/`.ruff_cache`/`*.pyc`), `skills/migrate-bootstrap/bootstrap.py`, `skills/migrate-orchestrate/orchestrate.py`, and `contracts/migration-phases.yaml`. Verified by `test_copies_engine_helpers_and_contract` (test:35-47) and the runnable-engine test `test_fixture_target_engine_is_runnable` (test:159-181, invokes `next_action.py --help`, asserts exit 0).
- **AC2 — `#!/usr/bin/env bash` + `set -euo pipefail`; rejects `..`/abs-escape/symlink-escape (`PATH_ESCAPE`, non-zero):** PASS.
  Shebang `install-engine.sh:1`, `set -euo pipefail:30`. Lexical `..` rejection `:70-73`; realpath-containment `:75-110`; `MISSING_ARG` precedes path resolution `:45-48`. Verified by `test_dotdot_component_rejected` (test:65-72, also asserts nothing copied) and `test_symlink_escape_rejected` (test:75-85). Assertions are strict (`!= 0` + `"PATH_ESCAPE" in res.stderr`).
- **AC3 — idempotent; engine-owned files refreshed; consumer files outside engine dir untouched; no duplication:** PASS.
  Remove-then-recopy of engine-owned roots only (`:143-166`); `scripts/` never wholesale-deleted. Verified by `test_rerun_is_noop_and_preserves_consumer_files` (test:89-101 — byte-equality across re-run + consumer `my-custom.py` preserved) and `test_rerun_removes_stale_engine_file_but_keeps_consumer_file` (test:104-123 — stale engine file reclaimed, sibling consumer file preserved). Both assert exact byte/text values (no loose matchers).
- **AC4 — docs describe two-step contract + the extension points:** PASS.
  `README.md:16-95` (two-step contract, why-two-steps), `:99-118` (five extension points: source-enumeration, lineage, artifact-generation, CI, probe — named in `SKILL_BY_PHASE`). Contract-checked by `test_readme_documents_two_step_and_extension_points` (test:200-213).
- **AC5 — fixture-target round-trip against `adev-migrations-eval` yields runnable engine; re-run no-op diff:** PASS.
  `test_fixture_target_bootstrap_and_noop_rerun` (test:127-156) bootstraps a tmp copy of the fixture, asserts engine/contract/orchestrate present, byte-equal re-run, and that the committed fixture is left untouched (`fixture_src/.context-index` absent). Confirmed executed, not skipped (fixture present at `fixtures/adev-migrations-eval`).
- **AC6 — all quality gates pass; no constitutional violations:** PASS (see Check 1 and Check 4).

Error cases: all four codes (`MISSING_ARG`, `PATH_ESCAPE`, `NO_CONTEXT_INDEX`, `ENGINE_SOURCE_MISSING`) have dedicated assertions (test:50-61, 65-85, 184-196). `ENGINE_SOURCE_MISSING` fail-fast verified to copy nothing (test:196).

Test integrity: assertions are strict and deterministic (exact byte comparisons, exact error-code substrings, existence checks on known paths). No loose matchers, conditional skips of assertions, never-failing assertions, or runtime-data assertions found. The two `pytest.skip` guards (test:132-134, 165-167) only skip when the fixture is absent — they do not weaken assertions when it is present.

## Cross-Repo Dependency Validation — N/A

No workspace detected; no cross-repo `depends-on` references.

## Check 4: Constitution Compliance — PASS

- **Architecture boundaries:** PASS. No requires-approval boundary crossed — no change to `contracts/migration-phases.yaml` schema, `SKILL_BY_PHASE` shape, backend adapter interface, or `adev-extension.yaml` manifest schema. Work is autonomous-tier (new bootstrap script + tests + docs).
- **Non-negotiable principles:** PASS.
  - P2 *Idempotency* — engine-owned refresh, no consumer clobber (`install-engine.sh:135-166`).
  - P3 *Backend/tooling-agnostic* — no vendor hardcoded; README documents drivers as consumer-supplied extension points (`README.md:99-118`).
  - P4 *Credentials by name only* — driver-config example uses env-var **names** (`SOURCE_API_TOKEN`, `SOURCE_DB_PASSWORD`) with no literals (`README.md:120-138`); test asserts no `"Bearer "` literal (test:209). The script references no credentials.
  - P5 *No AI attribution* — README contains no `co-authored-by` / `generated with`; asserted by test:210-213.
  - P6 *Fail visibly* — every error path uses a named code to stderr with non-zero exit (`install-engine.sh:39-43, 46-48, 113-115, 123-128`).
- **Coding standards:** PASS. kebab-case skill/file naming; bash script is stdlib-first (`#!/usr/bin/env bash`, `set -euo pipefail`); structured JSON summary on stdout (`:168-170`); path safety mirrors `engine/path_safety.py` and rejects `..`/absolute/symlink escapes at dispatch time.

## Check 8: Boundary Compliance — N/A

No `.context-index/governance/` directory configured — no boundary rules.

## Check 9: Transition Gates — N/A

No `governance/gates.yaml` — no transitions configured.

## Check 11: Visual Verification — N/A

No UI files in the implementation diff (bash script + Python tests + Markdown). Not applicable.

---

**Summary:** 5 checks passed (1, 1.5, 1.6, 2, 4), 3 N/A (8, 9, 11). No failures. All six acceptance criteria satisfied, including the charter-mandated fixture-target round-trip. Constitution principles P2–P6 honored. Quality gates green (11/11 spec tests, 18/18 extension suite, ruff clean).

Scope note: gates were scoped to `extensions/data-migration/` per the known pre-existing repo-wide `ImportPathMismatchError` (duplicate `conftest.py` names) and pre-existing `fixtures/adev-migrations-eval/` failures — both outside this spec's source roots.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, 13 were relocated by `check-set-restructure.spec.md` to `/adev:review-specs`, `/adev:hygiene` Audit Pass 20, `/adev:reconcile`, and the post-validate heuristic-extraction hook. The gaps in numbering are intentional.
