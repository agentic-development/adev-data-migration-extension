# Validation Report: adev-extension.yaml Manifest

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/extension-packaging/extension-manifest.spec.md
> **Plan:** .context-index/specs/features/extension-packaging/extension-manifest.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS
- Tests: PASS — `pytest extensions/data-migration/tests/test_extension_manifest.py -q` → 7 passed in 0.22s (repo-root uv .venv, PyYAML 6.0.3).
- Lint: PASS — `ruff check extensions/data-migration/tests/test_extension_manifest.py` → All checks passed.

> Scope note: no `.context-index/governance/gates.yaml` exists in this dev repo, so Check 1 is run from the constitution's documented gates (`pytest -q`, `ruff check`) scoped to this spec's source root (`extensions/data-migration/tests/test_extension_manifest.py`). A repo-wide pytest hits a known pre-existing `ImportPathMismatchError` from duplicate `tests/conftest.py` names, and the `fixtures/adev-migrations-eval/` suite has pre-existing failures outside this spec's source roots — neither is a gate failure for this spec.

## Check 1.5: Source Manifest Verification — PASS
- `adev source-manifest verify` → PASS — source manifest matches (sha: b02f9bf).
- Git-tracked sub-check: all three source files committed —
  - `extensions/data-migration/adev-extension.yaml` (99647ab)
  - `extensions/data-migration/samples/migration-phases.reference.md` (c95396a)
  - `extensions/data-migration/tests/test_extension_manifest.py` (99647ab)

## Check 1.6: Code-Side Drift — PASS
- `adev verify spec --check-drift` → `{"drifted": false}`. No drift.

## Check 2: Spec Compliance — PASS
- **AC1 — Manifest validates against adev's extension-manifest schema:** PASS. `adev-extension.yaml:16` `name: data-migration` (kebab-case), `:17` `version: 0.1.0` (semver), `:23-24` `requires.adev: ">=0.27.0"`. Verified by `test_extension_manifest.py:83-114` (`test_manifest_schema_valid`), which shells out to the authoritative adev Node validator `parseExtensionManifest` and asserts `valid is True`.
- **AC2 — provides.{skills,domain-profile,governance,samples} wired:** PASS. `provides.skills` both entries (`adev-extension.yaml:31-38`); `provides.domain-profile` `extends: data-engineering` (`:45-48`); `provides.governance` two review reviewers + one validate gate (`:64-88`); `provides.samples` one entry (`:96-98`). Verified by `test_skills_and_domain_wired:117-130`, `test_governance_read_only:133-155`, `test_sample_present:175-182`.
- **AC3 — Engine NOT in any provides.\*:** PASS. No engine/backend/helper-script path in the manifest. `test_engine_absent_from_provides:158-172` deep-walks every `provides.*` string forbidding `engine/`, `backends/`, `install-engine`, `bootstrap.py`, `orchestrate.py`, and a standalone `engine` path segment.
- **AC4 — install merges all four channels without error/warning:** PASS. `test_install_dry_run:260-281` installs into a throwaway scratch consumer (no-side-effect dry-run equivalent), asserting `rep["warnings"] == []` and bootstrap+orchestrate registered, domain present, review+validate present, sample present.
- **AC5 — installed_extensions stamped in consumer manifest.yaml:** PASS. `test_fixture_target_install:319-321` asserts `"installed_extensions"` and `"data-migration"` present in the consumer's stamped `manifest.yaml`.
- **AC6 — governance entries are read-only reviewers/quality-gates (no side-effecting shell/network):** PASS. Reviewers are LLM prompts with `profile: read-only` (`adev-extension.yaml:67-79`); the validate gate uses an argv list `command: ["pytest","-q"]` with `profile: read-only` (`:83-88`) — never a shell string. `test_governance_read_only:143-155` enforces argv-list-only commands, `profile == read-only`, and rejects network tokens (http/https/curl/wget/ssh/nc/ftp).
- **AC7 — Fixture-target (charter contract):** PASS. `test_fixture_target_install:284-325` copies `fixtures/adev-migrations-eval` into a tmp dir, installs, and asserts both skills registered, `extends: data-engineering` present, governance review+validate merged, sample present, `installed_extensions` stamped, and the committed fixture is untouched (`fixture/.context-index` absent).
- **AC8 — All quality gates pass; no constitutional violations:** PASS. See Check 1 (7 tests, ruff clean) and Check 4.

Test integrity: assertions are strict (exact-value `==`, set-superset `<=`, `warnings == []`, on-disk existence checks). No loose matchers, conditional skips around assertions, or always-true assertions. Skips are bounded to genuinely-unavailable preconditions (node/adev not on PATH) with clear reasons — not assertion suppression.

## Cross-Repo Dependency Validation — N/A
- No workspace detected and no cross-repo `depends-on` references. Single-repo validation.

## Check 4: Constitution Compliance — PASS
- **Architecture boundaries:** PASS. Authoring `adev-extension.yaml` to the EXISTING documented manifest schema is the in-scope deliverable (operator-confirmed). The Requires-Human-Approval boundary is "**Breaking** the `adev-extension.yaml` manifest schema or the install/bootstrap contract" — this implementation conforms to the schema (validated by the real Node validator) rather than breaking it, and does not bump/tag/publish. No boundary crossed.
- **Non-negotiable principles:** PASS.
  - P3 (Backend-/tooling-agnostic): the manifest wires generic surfaces; the sample (`migration-phases.reference.md:9-13`) keeps schema concepts vendor-neutral, with `dbt`/`DuckDB` appearing only inside example argv **values**, never as schema fields.
  - P4 (Credentials by name only): no literal token/cookie/bearer anywhere in the manifest; `requires.adev` is a version range.
  - P5 (No AI attribution): no AI-attribution trailers in the committed manifest/sample/test commits.
  - "Honor the install-channel constraint" (System Constitution Reference in the spec): the Python engine and skill helper scripts are kept out of `provides.*` and delivered out-of-band by `bin/install-engine.sh` — asserted by `test_engine_absent_from_provides`.
- **Coding standards:** PASS. kebab-case extension/skill names; argv-style governance command (no shell string); YAML comments document the read-only / no-attack-surface intent.

## Check 8: Boundary Compliance — N/A
- No `.context-index/governance/` directory configured in this dev repo. "No governance directory configured."

## Check 9: Transition Gates — N/A
- No `governance/gates.yaml` transitions configured. "No transitions configured."

## Check 11: Visual Verification — N/A
- No UI files in the implementation diff (YAML manifest, Markdown sample, Python test). Visual verification not applicable.

---

**Summary:** 5 passed (Checks 1, 1.5, 1.6, 2, 4), 0 failed, 3 N/A (Checks 8, 9, 11). The implementation satisfies all 8 acceptance criteria, stays within charter scope, respects the constitution, and passes all quality gates.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, and 13 have been relocated by `check-set-restructure.spec.md`. See `/adev:review-specs` (ADR/cross-cutting/specialist/charter consistency), `/adev:hygiene` Audit Pass 20 (platform drift), `/adev:reconcile` (lifecycle reconciliation), and `hooks/post-validate-extract-heuristics` (heuristic extraction).
