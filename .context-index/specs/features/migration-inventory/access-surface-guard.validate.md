# Validation Report: Access-surface guard (centralization invariant enforcement)

> **Date:** 2026-06-23
> **Spec:** .context-index/specs/features/migration-inventory/access-surface-guard.spec.md
> **Plan:** .context-index/specs/features/migration-inventory/access-surface-guard.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS

Two fast-tier gates from `governance/gates.yaml` (governance overrides the bundled software starter):

- Check 1a (fast): `.venv/bin/python -m pytest -q` — PASS (584 passed, 28 skipped, 8.4s)
  - The 28 skips are expected: rustworkx-dependent path tests skip when rustworkx is not installed, plus other optional-dependency suites.
- Check 1a (fast): `ruff check extensions/data-migration` — PASS ("All checks passed!")

Integration tier (1b): no gates configured — skipped.
E2E tier (1c): no gates configured — skipped.

## Check 1.5: Source Manifest Verification — PASS
- `adev source-manifest verify` → `Check 1.5: PASS — source manifest matches (sha: 076adeb)`
- Implementation-existence (git-tracked) check: `extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py` committed in `39402b8` / `ac45837`. PASS.

## Check 1.6: Code-Side Drift Warning — PASS
- `adev verify spec --check-drift` → `{"drifted":false,...}`. No drift. Non-blocking.

## Check 2: Spec Compliance — PASS

All six acceptance criteria verified against the actual implementation
(`extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py`, read in full):

- **Out-of-module `inventory.db` open fails with file+line** — PASS.
  `_scan_source` (line 64-81) flags any line with the `inventory.db` literal + an access token
  (`sqlite3.connect`/`open(`/`read_text`/`read_bytes`/`json.load`), emitting `relpath:line:text`
  (line 80). Positive control `test_guard_is_not_vacuous_positive_control_db` (line 150) asserts the
  flag. Empirically reconfirmed: an injected `engine/_tmp_validate_violator.py` failed
  `test_real_tree_has_no_out_of_module_store_access` with the exact offender line.
- **Out-of-module `inventory.jsonl` read/parse fails** — PASS.
  Same matcher covers the JSONL literal; `test_guard_is_not_vacuous_positive_control_jsonl` (line 163).
- **Access from within the allowlisted module passes** — PASS.
  `_iter_scanned_files` skips `_ALLOWLIST_RESOLVED` (store.py/db.py/jsonl_io.py, line 56-61, 106-107)
  and any `tests/`/`__pycache__` path; `test_guard_allows_clean_source` (line 177) confirms clean
  store-API source yields zero offenders.
- **Deliberate-violation fixture proves the guard fires, excluded from the real tree** — PASS.
  Controls feed in-test source *strings* to `_scan_source` (lines 150-175), never real `.py` files,
  so they cannot pollute the real-tree scan (criterion 4 honored precisely).
- **Guard runs under pytest and blocks CI on violation** — PASS.
  File is under `engine/tests/`, discovered by the standard `pytest -q` gate (the constitution's
  quality gate). Empirically: injecting a real-tree violator turned the full gate red; removing it
  returned green.
- **Quality gates pass; no constitutional violations** — PASS (see Check 1 and Check 4).

Test integrity: assertions are strict (`== 1`, `== []`, `.startswith("fake/driver.py:3:")`,
`pytest.raises(AssertionError)` with message substring check) — no loose matchers, no conditional
skips, no always-true assertions. A benign-mention negative control
(`test_guard_ignores_bare_filename_mention_without_access`, line 187) guards against false positives.

## Cross-Repo Dependency Validation — N/A
No cross-repo `depends-on` references; single-repo validation.

## Check 4: Constitution Compliance — PASS
- **Architecture boundaries** — PASS. Additive test-only file; no engine/contract/manifest/backend
  changes, no new services or schema changes. Within the "Adding tests and fixtures" autonomous zone.
- **Non-negotiable principles** — PASS.
  - Principle 3 (backend/tooling-agnostic, build-enforced centralization): the guard is generic
    source-text scanning with no vendor coupling (no Databricks/ADF/beads/target-framework literals).
  - Principle 6 (fail visibly): offenders surfaced as `relpath:line:text`; a missing allowlist entry
    fails visibly naming the path (`_assert_allowlist_exists`, line 123-126;
    `test_allowlist_missing_path_fails_visibly`, line 198).
  - Principle 5 (no AI attribution): both commits (`39402b8`, `ac45837`) carry only `Spec:` /
    `Plan-task:` trailers — zero `Co-Authored-By` / "Generated with" / Claude / 🤖 attribution.
- **Coding standards** — PASS. snake_case Python, stdlib-first (`pathlib`, `pytest` only), explicit
  enumerated allowlist (no glob), single-source-of-truth pattern mirrored from the existing
  typed-node grep guard.

## Check 8: Boundary Compliance — N/A
No `governance/boundaries.yaml` configured → PASS (no rules).

## Check 9: Transition Gates — SKIP
No `implement-to-validate` / `implement-to-merge` transitions in `governance/gates.yaml`.

## Check 11: Visual Verification — N/A (SKIP)
No UI files in the diff (Python test module only); spec Visual Expectations: "None — a build/test-time
guard." Case A (no UI files, Playwright not required).

---

**Summary:** 6 passed (Check 1, 1.5, 1.6, 2, 4), 2 N/A (Check 8 boundaries, Check 11 visual),
1 skipped (Check 9 transitions). Zero failures. Non-vacuity of the guard was proven empirically
(injected violator → real-tree assertion fired with actionable file+line → cleanup → green). No
AI-attribution trailers in any commit touching the implementation.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, and 13 have been
> relocated by `check-set-restructure.spec.md` to `/adev:review-specs`, `/adev:hygiene` Audit Pass 20,
> `/adev:reconcile`, and the post-validate heuristic-extraction hook.
