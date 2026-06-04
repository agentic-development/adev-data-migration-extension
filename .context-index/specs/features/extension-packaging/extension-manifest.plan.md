# Implementation Plan: adev-extension.yaml Manifest

> **Methodology:** adev
> **Charter:** .context-index/specs/features/extension-packaging/charter.md
> **Spec:** .context-index/specs/features/extension-packaging/extension-manifest.spec.md
> **Review:** PASS (2026-06-03)
> **Platform:** adev extension (Claude Code plugin), Python 3.11+ / Node.js >=18, YAML manifest validated against adev `lib/extensions/manifest-schema.mjs`

**Goal:** Author `extensions/data-migration/adev-extension.yaml` — the installable manifest that wires the already-built skills, domain profile, governance entries, and at least one golden sample through the only channels `adev extension install` supports, while keeping the engine out of `provides.*`.

**Architecture:** The manifest is a static YAML artifact validated against adev's extension-manifest schema (`name` kebab-case, semver `version`, `requires.adev` range) and the recognized `provides.*` slots (`skills`, `domain-profile`, `governance`, `samples`) defined in `lib/extensions/install.mjs` + the reference template `templates/adev-extension.example.yaml`. Per the spec's "Honor the install-channel constraint" principle, the engine is delivered out-of-band by the sibling `bin/install-engine.sh` (separate spec) and is never routed through `provides`. Verification is layered: deterministic schema validation (Node `parseExtensionManifest`), an engine-absence inspection test, a local `adev extension install` dry-run/run into a scratch consumer, and the charter-mandated fixture-target check against `fixtures/adev-migrations-eval`.

---

## File Structure

**Create:**
- `extensions/data-migration/adev-extension.yaml` — the extension manifest (name, version, description, requires.adev, provides.{skills,domain-profile,governance,samples})
- `extensions/data-migration/samples/migration-phases.reference.md` — golden sample wired via `provides.samples` (the fixture's reference phase contract, wrapped as an annotated sample)
- `extensions/data-migration/tests/test_extension_manifest.py` — manifest schema validation, engine-absence inspection, install dry-run, fixture-target test

**Reference (read, do not modify):**
- `~/.claude/plugins/cache/agentic-development/adev/0.27.7/templates/adev-extension.example.yaml` — canonical `provides.*` slot shapes; follow this template
- `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/extensions/manifest-schema.mjs` — the validator the manifest must satisfy (name/version rules)
- `~/.claude/plugins/cache/agentic-development/adev/0.27.7/lib/extensions/install.mjs` + `content-install.mjs` — install-channel semantics (what each `provides.*` slot copies)
- `extensions/data-migration/skills/migrate-bootstrap/SKILL.md`, `extensions/data-migration/skills/migrate-orchestrate/SKILL.md` — skill source dirs wired under `provides.skills`
- `extensions/data-migration/domain/` — the `data-migration` domain profile dir wired under `provides.domain-profile` (extends `data-engineering`)
- `extensions/data-migration/domain/reviewers.yaml`, `extensions/data-migration/domain/gates.yaml` — governance entries source content for `provides.governance`
- `extensions/data-migration/contracts/migration-phases.yaml` — source of the golden sample content

---

## Context Packets

### Task 1 Context (golden sample)
- Spec: `extension-manifest.spec.md` (criterion: `provides.samples` wires at least one sample; Task Map "provides.samples")
- Charter: `charter.md` (capability: Golden samples)
- Source file (full read): `extensions/data-migration/contracts/migration-phases.yaml`
- Reference: `templates/adev-extension.example.yaml` (provides.samples slot shape)

### Task 2 Context (manifest scaffold + skills + domain)
- Spec: `extension-manifest.spec.md` (criteria 1, 2 partial; Task Map "Manifest scaffold", "provides.skills", "provides.domain-profile")
- Charter: `charter.md` (capability: `adev-extension.yaml` manifest)
- Reference (full read): `templates/adev-extension.example.yaml`
- Reference (signatures): `lib/extensions/manifest-schema.mjs` (NAME_PATTERN, SEMVER_PATTERN, recognized provides slots)
- Source dirs to wire: `extensions/data-migration/skills/{migrate-bootstrap,migrate-orchestrate}/SKILL.md`, `extensions/data-migration/domain/`

### Task 3 Context (provides.governance)
- Spec: `extension-manifest.spec.md` (criteria 2, 6: governance entries are read-only reviewers/quality-gates, no side-effecting shell/network)
- Charter: `charter.md` (capability: `adev-extension.yaml` manifest)
- Source content: `extensions/data-migration/domain/reviewers.yaml`, `extensions/data-migration/domain/gates.yaml`
- Reference: `templates/adev-extension.example.yaml` (governance slot: target/entries, merge-by-id, `profile: read-only`, argv `command`)

### Task 4 Context (engine-absence guard + schema validation tests)
- Spec: `extension-manifest.spec.md` (criteria 1, 3: schema validates; engine absent from all provides.*)
- Charter: `charter.md` (invariant: Honor the install-channel constraint)
- Reference: `lib/extensions/manifest-schema.mjs` (parseExtensionManifest entrypoint for validation)

### Task 5 Context (install + fixture-target)
- Spec: `extension-manifest.spec.md` (criteria 4, 5, 7: install merges skills+domain+governance+samples; `installed_extensions` stamped; fixture-target)
- Charter: `charter.md` (Quality Attributes: Install-correctness; **Fixture-target verification** — non-negotiable)
- Fixture: `fixtures/adev-migrations-eval/`
- Reference: `lib/extensions/install.mjs` (install entrypoint / CLI surface)

---

## Parallelization

- Group A (sequential): Task 2 → Task 3 (both edit `adev-extension.yaml`)
- Group B (independent): Task 1 (creates the sample file; no overlap with the manifest)
- Group C (sequential, depends on A+B): Task 4 → Task 5 (validation + install/fixture tests read the finished manifest)

Group B can run in parallel with Group A. Group C runs after A and B complete.

---

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Curate golden sample (reference phase contract) | small | unit | — | 1 create |
| 2 | Manifest scaffold + provides.skills + provides.domain-profile | small | unit | — | 1 create |
| 3 | provides.governance (read-only reviewers/quality-gates) | medium | unit | Task 2 | 0 create, 1 modify |
| 4 | Schema validation + engine-absence inspection tests | medium | unit | Task 2, Task 3 | 1 create |
| 5 | Install merge + fixture-target verification | medium | integration | Task 1, Task 2, Task 3, Task 4 | 0 create, 1 modify |

---

## Test Infrastructure Requirements

> These requirements must be satisfied before integration tests can run.
> Tasks without these prerequisites will produce setup errors, not test failures.
> **Never record actual credential values in plan output or spec files — env var names only.**

### External Systems

| System | Required By | Strategy |
|--------|-------------|----------|
| adev CLI (`adev extension install`) on PATH | Task 5 | integration |
| `fixtures/adev-migrations-eval` working tree present | Task 5 | integration |

### Credentials / Environment Variables

None. The manifest, install, and fixture-target checks are local filesystem operations with no network or secret access.

### Pre-Provisioned State

- [ ] `adev` CLI available on PATH (already used by this repo's tooling)
- [ ] `fixtures/adev-migrations-eval` submodule checked out (present in working tree)

### CI Configuration

The fixture-target install test (Task 5) installs into a scratch/temp consumer copy, never mutating the committed fixture. Run with:
```bash
pytest extensions/data-migration/tests/test_extension_manifest.py -q
```

---

## Heuristics

_No module-scoped heuristics registered for `extension-packaging` at plan time._

---

## Task Structure

### Task 1: Curate golden sample (reference phase contract) [specialist: none]

**Charter capability:** Golden samples
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/samples/migration-phases.reference.md`
- Test: `extensions/data-migration/tests/test_extension_manifest.py` (sample-presence assertion, authored in Task 4)

**Tests:** `extensions/data-migration/tests/test_extension_manifest.py` — asserts the sample file exists and is referenced by `provides.samples`.

**Context to load:**
- `extensions/data-migration/contracts/migration-phases.yaml` (sample source content)
- `templates/adev-extension.example.yaml` (samples slot shape)

- [ ] **Write failing test** — defer the assertion to Task 4 (single test module). For Task 1, the "failing" signal is the absent file; create a placeholder assertion in the shared test or rely on Task 4's `test_sample_present` which fails until this file exists.

- [ ] **Implement** — Create `samples/migration-phases.reference.md`: a short annotated markdown sample that embeds (or fenced-references) the reference `migration-phases.yaml` phase contract and explains, in 2-4 lines, that it is the canonical phase-contract shape a consumer adapts. Keep it vendor-neutral (no source-system/cloud/target-framework as schema concepts).

- [ ] **Verify** — `ls extensions/data-migration/samples/migration-phases.reference.md` exists; content references the phase-contract schema marker `migration-phases@1`.

- [ ] **Commit**

Branch (if not already created): `feat/extension-packaging/extension-manifest`
```bash
git add extensions/data-migration/samples/migration-phases.reference.md
git commit -m "feat(extension-packaging): add reference phase-contract golden sample"
```

---

### Task 2: Manifest scaffold + provides.skills + provides.domain-profile [specialist: none]

**Charter capability:** `adev-extension.yaml` manifest
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** —
**Files:**
- Create: `extensions/data-migration/adev-extension.yaml`
- Test: `extensions/data-migration/tests/test_extension_manifest.py` (authored in Task 4)

**Tests:** `extensions/data-migration/tests/test_extension_manifest.py` — schema-valid name/version, `provides.skills` lists both skills, `provides.domain-profile` has `extends: data-engineering`.

**Context to load:**
- `templates/adev-extension.example.yaml` (full template)
- `lib/extensions/manifest-schema.mjs` (NAME_PATTERN kebab-case, SEMVER_PATTERN)

- [ ] **Write failing test** — covered by Task 4's `test_manifest_schema_valid` and `test_skills_and_domain_wired` (fail until the manifest exists).

- [ ] **Implement** — Author `adev-extension.yaml`:
  - `name: data-migration` (kebab-case), `version: 0.1.0` (semver), `description`, `author`.
  - `requires.adev: ">=0.27.0"` (satisfiable range; matches installed adev 0.27.7).
  - `provides.skills`: two entries — `migrate-bootstrap` (`source_dir: skills/migrate-bootstrap`) and `migrate-orchestrate` (`source_dir: skills/migrate-orchestrate`), each with a one-line `description` matching the SKILL.md frontmatter.
  - `provides.domain-profile`: `name: data-migration`, `path: domain`, `extends: data-engineering`.
  - Do NOT add any engine path to `provides.*`.

- [ ] **Verify** — `node -e "import('<ADEV>/lib/extensions/manifest-schema.mjs').then(m=>console.log(m.parseExtensionManifest(require('fs').readFileSync('extensions/data-migration/adev-extension.yaml','utf8')).valid))"` prints `true`.

- [ ] **Commit**
```bash
git add extensions/data-migration/adev-extension.yaml
git commit -m "feat(extension-packaging): scaffold adev-extension.yaml with skills + domain-profile"
```

---

### Task 3: provides.governance (read-only reviewers / quality-gates) [specialist: none]

**Charter capability:** `adev-extension.yaml` manifest
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Modify: `extensions/data-migration/adev-extension.yaml` (add `provides.governance`)
- Test: `extensions/data-migration/tests/test_extension_manifest.py` (authored in Task 4)

**Tests:** `extensions/data-migration/tests/test_extension_manifest.py` — asserts `provides.governance` entries are present, target recognized files (`validate.yaml` / `review.yaml`), carry explicit `id`, and (for any quality-gate) use an argv `command` with `profile: read-only` and no shell string / network command.

**Context to load:**
- `extensions/data-migration/domain/reviewers.yaml`, `extensions/data-migration/domain/gates.yaml` (source entries)
- `templates/adev-extension.example.yaml` (governance slot: `{target, entries[]}`, merge-by-id, argv command, explicit profile)

- [ ] **Write failing test** — covered by Task 4's `test_governance_read_only` (fails until `provides.governance` is added).

- [ ] **Implement** — Add `provides.governance` as an array of `{target, entries[]}`:
  - At least one read-only reviewer entry (e.g. `target: review.yaml` with the migration-contract / cross-spec-seam reviewer `id`s, `dispatch: always`).
  - If wiring a quality-gate (`target: validate.yaml`), it MUST use an argv `command` (never a shell string), `profile: read-only`, and reference no side-effecting shell/network operation — satisfying criterion 6. Prefer reviewers (inherently read-only) to minimize attack surface; document inline that entries are read-only.
  - Add a YAML comment noting these entries do not expand a consumer's attack surface (read-only).

- [ ] **Verify** — `parseExtensionManifest(...).valid === true` still holds; `provides.governance` present with explicit ids and no shell-string command.

- [ ] **Commit**
```bash
git add extensions/data-migration/adev-extension.yaml
git commit -m "feat(extension-packaging): wire read-only governance entries into manifest"
```

---

### Task 4: Schema validation + engine-absence inspection tests [specialist: none]

**Charter capability:** `adev-extension.yaml` manifest (invariant: Honor the install-channel constraint)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2, Task 3
**Files:**
- Create: `extensions/data-migration/tests/test_extension_manifest.py`

**Tests:** `extensions/data-migration/tests/test_extension_manifest.py` — this task authors the deterministic test suite.

**Context to load:**
- `lib/extensions/manifest-schema.mjs` (validation entrypoint `parseExtensionManifest`)
- `extensions/data-migration/adev-extension.yaml` (the artifact under test)

- [ ] **Write failing test** — Author the pytest module loading and asserting against `adev-extension.yaml` (parse YAML in Python; shell out to the Node validator via `subprocess` for the authoritative schema check, or replicate the kebab-case + semver rules in Python and additionally invoke the Node validator). Tests:
  - `test_manifest_schema_valid`: name kebab-case, version semver, `requires.adev` present and a satisfiable range; Node `parseExtensionManifest(...).valid is True`.
  - `test_skills_and_domain_wired`: both skills present with valid `source_dir`s that exist on disk; `provides.domain-profile.extends == "data-engineering"`.
  - `test_governance_read_only`: every governance entry has an explicit `id`; no quality-gate `command` is a string (must be a list/argv); no entry references a network operation.
  - `test_engine_absent_from_provides`: assert no `provides.*` value references the engine (no path containing `engine/`, `engine`, or `backends/`, and no `install-engine`).
  - `test_sample_present`: `provides.samples` lists at least one entry and the referenced file exists.

- [ ] **Verify test fails** — `pytest extensions/data-migration/tests/test_extension_manifest.py -q` initially fails only where the manifest is incomplete; once Tasks 1-3 are done these pass. (Author tests RED-first by writing assertions before the relevant manifest fields, then confirm GREEN after.)

- [ ] **Implement** — No production code; this task's deliverable IS the test. Fix any manifest gaps surfaced (loop back to Task 2/3 fields).

- [ ] **Verify test passes** — `pytest extensions/data-migration/tests/test_extension_manifest.py -q` PASS.

- [ ] **Commit**
```bash
git add extensions/data-migration/tests/test_extension_manifest.py
git commit -m "feat(extension-packaging): manifest schema + engine-absence tests"
```

---

### Task 5: Install merge + fixture-target verification [specialist: none]

**Charter capability:** `adev-extension.yaml` manifest (Install-correctness; **Fixture-target verification**)
**Strategy:** integration (source: detected, confidence: high) — requires the `adev` CLI and the eval fixture
**Depends on:** Task 1, Task 2, Task 3, Task 4
**Files:**
- Modify: `extensions/data-migration/tests/test_extension_manifest.py` (add install + fixture-target tests)

**Tests:** `extensions/data-migration/tests/test_extension_manifest.py::test_install_dry_run`, `::test_fixture_target_install`.

**Context to load:**
- `lib/extensions/install.mjs` (install entrypoint / CLI surface; dry-run semantics)
- `fixtures/adev-migrations-eval/` (target consumer)

- [ ] **Write failing test** — Add:
  - `test_install_dry_run`: run `adev extension install <local-path-to-extension> --dry-run` (or the supported dry-run invocation) into a temp consumer dir; assert exit 0 and that the plan would merge skills + domain + governance + samples with no error/warning.
  - `test_fixture_target_install`: copy `fixtures/adev-migrations-eval` into a tmp dir (never mutate the committed fixture), run `adev extension install` against it, then assert: both skills registered, `.context-index/domains/data-migration/` present with `extends: data-engineering`, governance entries merged, sample present, and `installed_extensions` stamped in the consumer's `manifest.yaml`. Skip the test with a clear reason if `adev` is not on PATH (so unit CI stays green).

- [ ] **Verify test fails** — fails before install wiring is correct / when the manifest is incomplete.

- [ ] **Implement** — No production code beyond the manifest already authored. If install surfaces a schema/channel error, fix the manifest (loop to Task 2/3). Ensure the dry-run path writes nothing.

- [ ] **Verify test passes** — `pytest extensions/data-migration/tests/test_extension_manifest.py -q` PASS (or skipped-with-reason where `adev` CLI is unavailable).

- [ ] **Commit**
```bash
git add extensions/data-migration/tests/test_extension_manifest.py
git commit -m "feat(extension-packaging): install merge + fixture-target verification"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q`
- Lint passes: `ruff check .`
- Manifest schema-valid: `parseExtensionManifest(adev-extension.yaml).valid === true`
- Engine absent from every `provides.*` block (inspection test)
- Install merge + fixture-target: `adev extension install` into `adev-migrations-eval` merges skills + domain + governance + samples and stamps `installed_extensions`
- All acceptance criteria from the spec satisfied; no constitutional violations
