# Implementation Plan: data-migration Domain Profile

> **Methodology:** adev
> **Charter:** .context-index/specs/features/domain/charter.md
> **Spec:** .context-index/specs/features/domain/data-migration-domain-profile.spec.md
> **Review:** PASS (2026-06-03)
> **Platform:** adev extension (Claude Code plugin), Python 3.11+ / Node.js >=18 / Markdown, test runner pytest + node:test

**Goal:** Ship the seven adev-recognized `data-migration` domain-profile files (migration-shaped, vendor-neutral, `extends: data-engineering`) plus a pytest schema/severity/fixture-target test suite, under `extensions/data-migration/domain/`.

**Architecture:** The profile is a set of static config artifacts (`charter-template.md`, `spec-template.md`, `reviewers.yaml`, `gates.yaml`, `verification.yaml`, `gate-config.yaml`, `test-config.yaml`) that `adev extension install` copies verbatim into a consumer's `.context-index/domains/data-migration/` (generating `domain.yaml` with `extends: data-engineering` itself — so `domain.yaml` is NOT authored here). Files must validate against adev's domain-config schema (recognized-filenames set in `lib/domains/constants.mjs`; reviewer-merge contract in `lib/domains/merge-reviewers.mjs`). The data-engineering reference profile under `.context-index/domains/data-engineering/` is the structural pattern to specialize; the extension's engine/backends modules (already shipped under `extensions/data-migration/engine/`) establish the pytest test conventions this module mirrors. Because the deliverables are markdown/YAML, the test strategy is schema-validation (pytest), not unit logic: every file is parsed/validated, `reviewers.yaml` is checked for valid severity stamping (no `DOMAIN_CONFIG_DEGRADED`), and the charter-level fixture-target installs the profile into a scratch copy of `fixtures/adev-migrations-eval` and asserts a clean `adev domain resolve`.

---

## File Structure

**Create:**
- `extensions/data-migration/domain/charter-template.md` — Migration charter template (entity types, source/target frameworks, lineage, phase-contract pointer; vendor-neutral)
- `extensions/data-migration/domain/spec-template.md` — Per-entity / per-phase spec template with a fixture-target slot
- `extensions/data-migration/domain/reviewers.yaml` — Migration reviewers incl. a cross-spec-seam reviewer (`INTERFACE_SHAPE_MISMATCH`, `ERROR_CODE_COLLISION`); valid `id`/`dispatch`/`profile`/`severity_cap` stamping
- `extensions/data-migration/domain/gates.yaml` — Migration quality gate(s)
- `extensions/data-migration/domain/verification.yaml` — Migration output verification
- `extensions/data-migration/domain/gate-config.yaml` — File exclusions + bash passthrough for migration projects
- `extensions/data-migration/domain/test-config.yaml` — Permitted test tools for migration projects
- `extensions/data-migration/domain/tests/__init__.py` — Test package marker (mirrors engine test layout)
- `extensions/data-migration/domain/tests/conftest.py` — Shared fixtures: profile dir path, recognized-filenames set, scratch-fixture copier
- `extensions/data-migration/domain/tests/test_recognized_files.py` — Profile contains exactly the seven recognized files; no reliance on non-recognized filenames
- `extensions/data-migration/domain/tests/test_yaml_well_formed.py` — All five YAML files parse + satisfy adev's domain-config schema shape
- `extensions/data-migration/domain/tests/test_reviewers_severity_stamping.py` — `reviewers.yaml` declares stampable reviewers (no `DOMAIN_CONFIG_DEGRADED`); cross-spec-seam reviewer present
- `extensions/data-migration/domain/tests/test_templates_vendor_neutral.py` — Charter+spec templates are migration-shaped yet carry no ADF/Databricks/dbt-specific tokens
- `extensions/data-migration/domain/tests/test_fixture_target.py` — Install profile into a scratch copy of `fixtures/adev-migrations-eval`, assert clean `adev domain resolve` (resolved_domain `data-migration`, extends `data-engineering`) and template render for a fixture entity

**Reference (read, do not modify):**
- `.context-index/domains/data-engineering/charter-template.md` — Parent template to specialize for migrations
- `.context-index/domains/data-engineering/spec-template.md` — Parent spec template to specialize
- `.context-index/domains/data-engineering/reviewers.yaml` — Reviewer shape (`id`/`dispatch`/`prompt`/`profile`/`context_pack`/`severity_cap`, `merge_strategy`)
- `.context-index/domains/data-engineering/{gates,verification,gate-config,test-config}.yaml` — Config shapes to specialize
- `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/domains/constants.mjs` — Recognized-filenames + config-type closed set
- `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/domains/merge-reviewers.mjs` — Reviewer-merge contract + `REVIEWER_DEFAULTS`
- `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/extensions/content-install.mjs` — How the installer copies recognized files + generates `domain.yaml`
- `extensions/data-migration/engine/tests/test_lifecycle_fixture_target.py` — Pytest fixture-target pattern (scratch copy + REPO_ROOT resolution) to mirror
- `fixtures/adev-migrations-eval/` — The eval fixture the charter-level fixture-target installs into

## Context Packets

### Task 1 Context (charter-template.md)
- Spec: `.context-index/specs/features/domain/data-migration-domain-profile.spec.md` (criteria: vendor-neutral migration-shaped templates; Actionable Task Map row 1)
- Charter: `.context-index/specs/features/domain/charter.md` (capability: Migration charter template)
- Reference (full read): `.context-index/domains/data-engineering/charter-template.md`
- Reference (closed set): `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/domains/constants.mjs` (DOMAIN_CONFIG_FILENAMES)
- Constitution: Principle "Backend- and tooling-agnostic by contract."

### Task 2 Context (spec-template.md)
- Spec: same (Behaviors: `/adev:specify` resolves the migration spec template w/ fixture-target slot)
- Charter: capability "Migration spec template"; Quality Attributes "Fixture-target verification"
- Reference (full read): `.context-index/domains/data-engineering/spec-template.md`

### Task 3 Context (reviewers.yaml)
- Spec: criterion "reviewers.yaml ... stamped severities (no DOMAIN_CONFIG_DEGRADED); cross-spec-seam reviewer INTERFACE_SHAPE_MISMATCH / ERROR_CODE_COLLISION"
- Charter: capability "Migration reviewers.yaml"
- Reference (full read): `.context-index/domains/data-engineering/reviewers.yaml`
- Reference (contract): `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/domains/merge-reviewers.mjs` (REVIEWER_DEFAULTS, required `id`, severity_cap)
- Constitution: Principle "Fail visibly."

### Task 4 Context (gates.yaml + verification.yaml)
- Spec: Actionable Task Map row 4; criterion "Every file validates against adev's domain-config schema"
- Charter: capability "Quality gates + verification"
- Reference: `.context-index/domains/data-engineering/{gates,verification}.yaml`

### Task 5 Context (gate-config.yaml + test-config.yaml)
- Spec: Actionable Task Map row 5
- Charter: capability "Gate/test config"
- Reference: `.context-index/domains/data-engineering/{gate-config,test-config}.yaml`

### Task 6 Context (test scaffolding + recognized-files + YAML schema tests)
- Spec: criterion "exactly the seven recognized files"; "Every file validates against adev's domain-config schema"
- Reference (mirror layout): `extensions/data-migration/engine/tests/` (pytest conventions, REPO_ROOT resolution)
- Reference (closed set): `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/domains/constants.mjs`

### Task 7 Context (severity-stamping + vendor-neutral tests)
- Spec: criterion "stamped severities (no DOMAIN_CONFIG_DEGRADED)"; "vendor-neutral (no ADF/Databricks/dbt specifics)"
- Reference (contract): `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/domains/merge-reviewers.mjs`

### Task 8 Context (fixture-target test)
- Spec: criterion "Fixture-target (charter contract): installing the profile into adev-migrations-eval yields a clean adev domain resolve"
- Charter: Quality Attributes "Fixture-target verification (charter-level, inherited by ALL specs)"
- Reference (mirror pattern): `extensions/data-migration/engine/tests/test_lifecycle_fixture_target.py`
- Reference (installer): `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/extensions/content-install.mjs` (installDomainProfile)
- Fixture: `fixtures/adev-migrations-eval/`

## Parallelization

- Group A (independent): Task 1 (charter-template.md)
- Group B (independent): Task 2 (spec-template.md)
- Group C (independent): Task 3 (reviewers.yaml)
- Group D (independent): Task 4 (gates.yaml + verification.yaml)
- Group E (independent): Task 5 (gate-config.yaml + test-config.yaml)
- Group F (sequential, depends on A–E): Task 6 → Task 7 → Task 8 (tests validate the artifacts produced above; Task 6 creates the shared conftest the later test tasks import)

Groups A–E touch disjoint files and can run concurrently. Group F runs after the artifacts exist.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Migration charter-template.md | medium | schema | — | 1 create |
| 2 | Migration spec-template.md (fixture-target slot) | medium | schema | — | 1 create |
| 3 | Migration reviewers.yaml (seam reviewer + stamping) | medium | schema | — | 1 create |
| 4 | gates.yaml + verification.yaml | small | schema | — | 2 create |
| 5 | gate-config.yaml + test-config.yaml | small | schema | — | 2 create |
| 6 | Test scaffold + recognized-files + YAML-schema tests | medium | schema | Tasks 1-5 | 4 create |
| 7 | Severity-stamping + vendor-neutral tests | medium | schema | Tasks 3,6 | 2 create |
| 8 | Fixture-target test (eval fixture round-trip) | medium | schema | Tasks 1-7 | 1 create |

## Strategy Summary

| Strategy | Tasks | Source |
|----------|-------|--------|
| schema | 8 | detected |

All tasks are schema/config validation (markdown + YAML domain-profile files validated with pytest against adev's domain-config schema and recognized-filenames set). No external infrastructure beyond the local `adev` CLI and the in-repo `fixtures/adev-migrations-eval` checkout is required, so no Test Infrastructure Requirements section is emitted.

## Task Structure

> Test strategy for every task is `schema` (config/markdown validation via pytest). "Write failing test" means add/extend a pytest case asserting the artifact's required shape; "Verify test fails" runs that case before the artifact exists (or before it has the required content). Tasks 1–5 author artifacts; their RED checks live in the test tasks (6–8) that follow. To keep each task self-contained and TDD-honest, Tasks 1–5 each add a minimal presence/shape assertion to the suite first, then author the file to satisfy it.

### Task 1: Migration charter-template.md [specialist: none]

**Charter capability:** Migration charter template
**Strategy:** schema (source: detected, confidence: high)
**Files:**
- Create: `extensions/data-migration/domain/charter-template.md`
- Test: `extensions/data-migration/domain/tests/test_templates_vendor_neutral.py` (presence assertion seeded here, fleshed out in Task 7)

**Context to load:**
- `.context-index/domains/data-engineering/charter-template.md` (specialize this)
- Charter Domain Model (entities DomainProfile/DomainFile/MigrationReviewer) and constitution principle "Backend- and tooling-agnostic by contract."

- [ ] **Write failing test** — add a case asserting `domain/charter-template.md` exists, is non-empty, and contains migration-shaped section headers (e.g. `Entity Types`, `Source` / `Target Framework`, `Data Lineage`, a phase-contract pointer) while containing none of the forbidden vendor tokens (`ADF`, `Databricks`, `dbt`, `Airflow`).
- [ ] **Verify test fails** — `pytest extensions/data-migration/domain/tests/test_templates_vendor_neutral.py -q` → FAIL (file missing).
- [ ] **Implement** — author `charter-template.md`: specialize the data-engineering template into a migration charter (entity types + their migration phases, source system + target framework as neutral placeholders `{{ source_system }}` / `{{ target_framework }}`, data lineage, a pointer to the phase contract `contracts/migration-phases.yaml`, fixture-target reference in Quality Attributes). Use `{{ }}` placeholders and HTML-comment guidance like the parent template. No vendor names.
- [ ] **Verify test passes** — same pytest invocation → PASS.
- [ ] **Commit**

Branch (if not already created): `feat/domain/migration-profile`
```bash
git add extensions/data-migration/domain/charter-template.md extensions/data-migration/domain/tests/test_templates_vendor_neutral.py
git commit -m "feat(domain): add migration charter-template"
```

### Task 2: Migration spec-template.md (fixture-target slot) [specialist: none]

**Charter capability:** Migration spec template
**Strategy:** schema (source: detected, confidence: high)
**Files:**
- Create: `extensions/data-migration/domain/spec-template.md`
- Test: `extensions/data-migration/domain/tests/test_templates_vendor_neutral.py`

**Context to load:**
- `.context-index/domains/data-engineering/spec-template.md` (specialize this)
- Charter Quality Attributes "Fixture-target verification" (the slot this template must carry)

- [ ] **Write failing test** — extend the vendor-neutral test to assert `domain/spec-template.md` exists, carries per-entity/per-phase sections and an explicit **Fixture-Target** slot (a section instructing each spec to verify against `fixtures/adev-migrations-eval`), and contains no vendor tokens.
- [ ] **Verify test fails** — pytest → FAIL (spec-template missing / no fixture-target slot).
- [ ] **Implement** — author `spec-template.md`: per-entity / per-phase behavioral contract with `{{ }}` placeholders, an Error Cases table, and a required **Fixture-Target** section template. Vendor-neutral.
- [ ] **Verify test passes** — pytest → PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/domain/spec-template.md extensions/data-migration/domain/tests/test_templates_vendor_neutral.py
git commit -m "feat(domain): add migration spec-template with fixture-target slot"
```

### Task 3: Migration reviewers.yaml [specialist: none]

**Charter capability:** Migration reviewers.yaml
**Strategy:** schema (source: detected, confidence: high)
**Files:**
- Create: `extensions/data-migration/domain/reviewers.yaml`
- Test: `extensions/data-migration/domain/tests/test_reviewers_severity_stamping.py` (seeded here, fleshed out in Task 7)

**Context to load:**
- `.context-index/domains/data-engineering/reviewers.yaml` (reviewer shape + `merge_strategy`)
- `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/domains/merge-reviewers.mjs` (required `id`; `REVIEWER_DEFAULTS` for `dispatch`/`profile`/`severity_cap`/`context_pack`)
- Constitution principle "Fail visibly."

- [ ] **Write failing test** — add a case asserting `reviewers.yaml` parses, every reviewer has a non-empty `id`, valid `dispatch`/`profile`/`severity_cap`, and that at least one reviewer is a cross-spec-seam reviewer whose prompt references `INTERFACE_SHAPE_MISMATCH` and `ERROR_CODE_COLLISION`.
- [ ] **Verify test fails** — `pytest extensions/data-migration/domain/tests/test_reviewers_severity_stamping.py -q` → FAIL (file missing).
- [ ] **Implement** — author `reviewers.yaml` with `merge_strategy: append` and migration reviewers: (a) a migration-contract reviewer (`severity_cap: blocker`), (b) a cross-spec-seam reviewer emitting `INTERFACE_SHAPE_MISMATCH` / `ERROR_CODE_COLLISION` (and `shell=False`/contract-representability checks per charter), each with explicit `id`/`dispatch`/`profile`/`severity_cap`/`prompt` so severity stamps without falling back to degraded all-warning.
- [ ] **Verify test passes** — pytest → PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/domain/reviewers.yaml extensions/data-migration/domain/tests/test_reviewers_severity_stamping.py
git commit -m "feat(domain): add migration reviewers.yaml with seam reviewer"
```

### Task 4: gates.yaml + verification.yaml [specialist: none]

**Charter capability:** Quality gates + verification
**Strategy:** schema (source: detected, confidence: high)
**Files:**
- Create: `extensions/data-migration/domain/gates.yaml`, `extensions/data-migration/domain/verification.yaml`
- Test: `extensions/data-migration/domain/tests/test_yaml_well_formed.py` (seeded here)

**Context to load:**
- `.context-index/domains/data-engineering/{gates,verification}.yaml`

- [ ] **Write failing test** — add cases asserting `gates.yaml` parses with a `gates:` list (each entry has `id`/`description`/`command`/`severity`/`tier`) and `verification.yaml` parses with `type`/`trigger_patterns`/`tool`.
- [ ] **Verify test fails** — `pytest extensions/data-migration/domain/tests/test_yaml_well_formed.py -q` → FAIL (files missing).
- [ ] **Implement** — author `gates.yaml` (migration quality gate, e.g. a parity/data-quality gate `command: ["pytest"]`, `severity: error`, `tier: fast`) and `verification.yaml` (output verification over migration artifact patterns, `tool: none`). Vendor-neutral.
- [ ] **Verify test passes** — pytest → PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/domain/gates.yaml extensions/data-migration/domain/verification.yaml extensions/data-migration/domain/tests/test_yaml_well_formed.py
git commit -m "feat(domain): add migration gates and verification config"
```

### Task 5: gate-config.yaml + test-config.yaml [specialist: none]

**Charter capability:** Gate/test config
**Strategy:** schema (source: detected, confidence: high)
**Files:**
- Create: `extensions/data-migration/domain/gate-config.yaml`, `extensions/data-migration/domain/test-config.yaml`
- Test: `extensions/data-migration/domain/tests/test_yaml_well_formed.py`

**Context to load:**
- `.context-index/domains/data-engineering/{gate-config,test-config}.yaml`

- [ ] **Write failing test** — extend `test_yaml_well_formed.py` to assert `gate-config.yaml` parses with `file_exclusions`/`bash_passthrough` lists and `test-config.yaml` parses with `permitted_tools`/`max_test_file_size`/`skip_patterns`.
- [ ] **Verify test fails** — pytest → FAIL (files missing).
- [ ] **Implement** — author `gate-config.yaml` (migration-appropriate file exclusions + bash passthrough) and `test-config.yaml` (permitted test tools e.g. `pytest`, `node:test`, plus `max_test_file_size`, `skip_patterns`). Vendor-neutral.
- [ ] **Verify test passes** — pytest → PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/domain/gate-config.yaml extensions/data-migration/domain/test-config.yaml extensions/data-migration/domain/tests/test_yaml_well_formed.py
git commit -m "feat(domain): add migration gate-config and test-config"
```

### Task 6: Test scaffold + recognized-files + YAML-schema completeness [specialist: none]

**Charter capability:** (cross-cutting validation for all capabilities)
**Strategy:** schema (source: detected, confidence: high)
**Depends on:** Task 1, Task 2, Task 3, Task 4, Task 5
**Files:**
- Create: `extensions/data-migration/domain/tests/__init__.py`, `extensions/data-migration/domain/tests/conftest.py`, `extensions/data-migration/domain/tests/test_recognized_files.py`
- Modify/finalize: `extensions/data-migration/domain/tests/test_yaml_well_formed.py`
- Test: `extensions/data-migration/domain/tests/test_recognized_files.py`

**Context to load:**
- `extensions/data-migration/engine/tests/test_lifecycle_fixture_target.py` (REPO_ROOT resolution + pytest style)
- `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/domains/constants.mjs` (the seven recognized filenames)

- [ ] **Write failing test** — `test_recognized_files.py`: assert the profile dir contains **exactly** the seven recognized files (`charter-template.md`, `spec-template.md`, `reviewers.yaml`, `gates.yaml`, `verification.yaml`, `gate-config.yaml`, `test-config.yaml`), that `domain.yaml` is NOT present (installer-generated), and that any extra non-recognized file is reported (warning-shaped assertion). Add `conftest.py` exposing a `profile_dir` fixture + `RECOGNIZED_FILES` constant.
- [ ] **Verify test fails** — `pytest extensions/data-migration/domain/tests/ -q` → FAIL until conftest + the seven files are all present and well-formed.
- [ ] **Implement** — create `__init__.py`, `conftest.py` (profile-dir path via REPO_ROOT, recognized-filenames set, a scratch-fixture copier helper for Task 8), and `test_recognized_files.py`; finalize `test_yaml_well_formed.py` to iterate all five YAML files.
- [ ] **Verify test passes** — pytest → PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/domain/tests/
git commit -m "test(domain): recognized-files and yaml-schema validation"
```

### Task 7: Severity-stamping + vendor-neutral tests [specialist: none]

**Charter capability:** Migration reviewers.yaml; templates (vendor-neutrality)
**Strategy:** schema (source: detected, confidence: high)
**Depends on:** Task 3, Task 6
**Files:**
- Finalize: `extensions/data-migration/domain/tests/test_reviewers_severity_stamping.py`, `extensions/data-migration/domain/tests/test_templates_vendor_neutral.py`
- Test: both files above

**Context to load:**
- `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/domains/merge-reviewers.mjs` (severity stamping; the conditions that produce `DOMAIN_CONFIG_DEGRADED` / `DOMAIN_CONFIG_MERGE_WARN`)
- conftest from Task 6

- [ ] **Write failing test** — finalize severity-stamping test to load `reviewers.yaml` and assert every reviewer would stamp (non-empty `id`, recognized `severity_cap`), i.e. the merge would emit no `DOMAIN_CONFIG_MERGE_WARN` for missing-id and the config is not degraded; finalize vendor-neutral test to scan all profile markdown for the forbidden token set and require the migration-shaped headers.
- [ ] **Verify test fails** — run before finalization → FAIL (assertions not yet complete / any stray vendor token).
- [ ] **Implement** — complete both test bodies (parse YAML, apply the recognized-id/severity rules; glob the two templates for tokens).
- [ ] **Verify test passes** — `pytest extensions/data-migration/domain/tests/ -q` → PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/domain/tests/test_reviewers_severity_stamping.py extensions/data-migration/domain/tests/test_templates_vendor_neutral.py
git commit -m "test(domain): severity-stamping and vendor-neutrality checks"
```

### Task 8: Fixture-target test (eval fixture round-trip) [specialist: none]

**Charter capability:** Fixture-target verification (charter-level, inherited by ALL specs)
**Strategy:** schema (source: detected, confidence: high)
**Depends on:** Task 1, Task 2, Task 3, Task 4, Task 5, Task 6, Task 7
**Files:**
- Create: `extensions/data-migration/domain/tests/test_fixture_target.py`
- Test: same

**Context to load:**
- `extensions/data-migration/engine/tests/test_lifecycle_fixture_target.py` (mirror the scratch-copy + REPO_ROOT pattern)
- `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/extensions/content-install.mjs` (`installDomainProfile` copies recognized files + writes `domain.yaml` with `extends`)
- `fixtures/adev-migrations-eval/`

- [ ] **Write failing test** — `test_fixture_target.py`: into a `tmp_path` scratch project (with a minimal `.context-index/`), copy the seven profile files into `.context-index/domains/data-migration/` and write `domain.yaml` (`extends: data-engineering`) the way the installer would; then run `adev domain resolve --module <fixture-entity>` (subprocess, `shell=False`) and assert JSON `resolved_domain == "data-migration"` and the chain extends `data-engineering`; assert the charter/spec templates render (placeholder substitution) for a fixture entity from `fixtures/adev-migrations-eval`. Skip gracefully (pytest.skip) if the `adev` CLI is unavailable on PATH, recording why.
- [ ] **Verify test fails** — `pytest extensions/data-migration/domain/tests/test_fixture_target.py -q` → FAIL (no resolution / templates absent) before profile is wired.
- [ ] **Implement** — write the round-trip test using `subprocess.run([... ], shell=False)` and the conftest scratch-copier; resolve REPO_ROOT for the fixture path.
- [ ] **Verify test passes** — pytest → PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/domain/tests/test_fixture_target.py
git commit -m "test(domain): fixture-target round-trip against adev-migrations-eval"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/domain/` or repo root)
- Lint passes: `ruff check .` (covers the test `.py` files; the YAML/Markdown profile files are validated by the pytest schema suite above)
- All seven recognized domain files validate against adev's domain-config schema / recognized-filenames set
- `reviewers.yaml` stamps severities (no `DOMAIN_CONFIG_DEGRADED`)
- Templates are vendor-neutral (no ADF/Databricks/dbt/Airflow tokens)
- Fixture-target: `adev domain resolve` is clean against the `adev-migrations-eval` fixture (`resolved_domain: data-migration`, extends `data-engineering`) and templates render
- All acceptance criteria from the spec satisfied
