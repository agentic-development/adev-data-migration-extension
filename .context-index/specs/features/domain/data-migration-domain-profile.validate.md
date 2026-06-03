# Validation Report: data-migration Domain Profile

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/domain/data-migration-domain-profile.spec.md
> **Plan:** .context-index/specs/features/domain/data-migration-domain-profile.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS

Gates for this profile deliverable: pytest (the 29-test suite under
`extensions/data-migration/domain/tests/`) + ruff, scoped to the domain source root. No
`.context-index/governance/gates.yaml` exists in this dev repo, so gates run from the
pipeline-declared deliverable scope.

- Check 1a (fast): `pytest extensions/data-migration/domain/tests/` — PASS (29 passed, 0.15s)
- Check 1a (fast): `ruff check extensions/data-migration/domain/` — PASS (All checks passed)

(Pre-existing failures inside `fixtures/adev-migrations-eval/` are outside this spec's source
roots and are not gate failures for this deliverable.)

## Check 1.5: Source Manifest Verification — PASS

- `adev source-manifest verify` → `PASS — source manifest matches (sha: d28c2ab)`
- Git-tracked check: all 7 shipped recognized files have a commit (`git log -1` non-empty each).

## Check 1.6: Code-Side Drift Warning — PASS

- `adev verify spec --check-drift` → `{"drifted": false}`. No drift flag set.

## Check 2: Spec Compliance — PASS

- Exactly the seven recognized files, nothing relying on a non-recognized shippable filename:
  **PASS** — profile dir lists `charter-template.md`, `spec-template.md`, `reviewers.yaml`,
  `gates.yaml`, `verification.yaml`, `gate-config.yaml`, `test-config.yaml`; no `domain.yaml`
  and no `validate.yaml` shipped (`tests/test_recognized_files.py:21-44`).
- Every file validates against the domain-config schema shape:
  **PASS** — all five YAML files parse to non-empty mappings with required fields
  (`tests/test_yaml_well_formed.py:36-99`); installer-emulation generates
  `domain.yaml` with `extends: data-engineering` (`tests/test_fixture_target.py:59-66, 91`).
- `reviewers.yaml` declares migration reviewers with valid `id`/`dispatch`/`profile`/`severity_cap`
  (stamped, no `DOMAIN_CONFIG_DEGRADED`), incl. a cross-spec-seam reviewer:
  **PASS** — `migration-contract-reviewer` and `cross-spec-seam-reviewer` each carry
  `id`, `dispatch: always`, `profile: reviewer-capable`, `severity_cap: blocker`
  (`reviewers.yaml:16-30`); seam reviewer emits `INTERFACE_SHAPE_MISMATCH` /
  `ERROR_CODE_COLLISION` (`reviewers.yaml:30`); merge-emulation yields zero degradation
  warnings (`tests/test_reviewers_severity_stamping.py:40-115`).
- Charter + spec templates migration-shaped yet vendor-neutral:
  **PASS** — charter carries Entity Types / Source / Target Framework / Data Lineage /
  Phase Contract / Fixture-Target sections (`charter-template.md:46-171`); spec carries
  Entity-and-Phase / Error Cases (with `UNKNOWN_DRIVER`/`PHASE_BLOCKED`/`PROBE_FAILED`) /
  Fixture-Target slot (`spec-template.md:40-116`); vendor-token sweep over all shipped
  `.md` + `.yaml` returns no matches (ADF/Databricks/dbt/Airflow).
- Fixture-target (charter contract): installing into `adev-migrations-eval` yields clean
  `adev domain resolve` (resolved_domain `data-migration`, extends `data-engineering`) and
  templates render for a fixture entity:
  **PASS** — `tests/test_fixture_target.py:79-149` installs the profile to a scratch project,
  runs the real `adev domain resolve` for fixture entity `order_summary`, asserts
  `resolved_domain == data-migration`, and renders both templates without leftover placeholders.
- All quality gates pass; no constitutional violations:
  **PASS** — see Check 1 and Check 4.

Test integrity: assertions are strict (exact set membership, explicit field/value checks,
`== "data-migration"`, exact placeholder-absence). The fixture-target round-trip CLI test skips
*gracefully* only when Node / the adev CLI is unavailable (recording the reason) — an acceptable
environment guard, not a weakened assertion. No loose matchers, no always-true assertions, no
conditional skips around the core invariants.

## Cross-Repo Dependency Validation — N/A

No workspace detected; spec carries no cross-repo `depends-on` references.

## Check 4: Constitution Compliance — PASS

- Architecture boundaries: **PASS** — work is "Adding tests and fixtures" + the shipped domain
  profile (Autonomous). No phase-contract schema, task-backend interface, extension-manifest
  schema, or release boundary was touched (those require human approval).
- Non-negotiable principles: **PASS** — "Backend- and tooling-agnostic by contract" (P3) honored:
  templates and configs are migration-shaped but carry no source-system / cloud / target-framework
  brand; `gates.yaml` command is a neutral `["pytest"]` argv a consumer overrides. "Fail visibly"
  (P6) honored: `reviewers.yaml` stamps severities so a consumer's review gate distinguishes
  blockers from warnings (no degraded all-warning fallback). "Credentials by name only" (P4):
  no inlined tokens in any shipped file. "No AI attribution" (P5): no AI-attribution content in
  artifacts.
- Coding standards: **PASS** — kebab-case filenames, snake_case Python tests, YAML single-line
  double-quoted reviewer prompts (the form adev's profile parser accepts); fixture-target test
  invokes the CLI via `shell=False` argv (path/shell safety).

## Check 8: Boundary Compliance — N/A

No `.context-index/governance/` directory configured in this dev repo.

## Check 9: Transition Gates — N/A

No `governance/gates.yaml` transitions configured.

## Check 11: Visual Verification — N/A

No UI files in the implementation diff (Markdown templates + YAML config + Python tests only).

---

**Summary:** 6 checks ran (1, 1.5, 1.6, 2, 4) — all PASS; 3 checks N/A (8, 9, 11) due to no
governance directory / no UI files. The data-migration domain profile satisfies every spec
acceptance criterion, respects the constitution (vendor-neutral, fail-visibly, creds-by-name),
and passes its quality gates (29/29 pytest, ruff clean).

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, and 13 have been
> relocated by `check-set-restructure.spec.md`. See `/adev:review-specs` (ADR / cross-cutting /
> specialist / charter consistency), `/adev:hygiene` Audit Pass 20 (platform drift),
> `/adev:reconcile` (lifecycle reconciliation), and the post-validate heuristic-extraction hook.
