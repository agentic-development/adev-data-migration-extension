# Live Spec: adev-extension.yaml Manifest

<!-- Live Spec within the extension-packaging charter.
     Parent Charter: .context-index/specs/features/extension-packaging/charter.md -->

---
charter: extension-packaging
kind: artifact
status: implemented
risk_level: low
milestone: v1
revision: 2
charter-revision: 2
created: 2026-06-03
updated: 2026-06-03
source-manifest:
  sha: "b02f9bf"
  files:
    - extensions/data-migration/adev-extension.yaml
    - extensions/data-migration/samples/migration-phases.reference.md
    - extensions/data-migration/tests/test_extension_manifest.py
  computed-at: "2026-06-04T00:08:12.595Z"
---

## Behavioral Contract

This spec defines **`extensions/data-migration/adev-extension.yaml`** — the manifest that makes the
extension installable. It wires the shippable surfaces of the other modules through the **only**
channels `adev extension install` supports: `provides.skills` (the two SKILL.md files),
`provides.domain-profile` (the `data-migration` profile, `extends: data-engineering`),
`provides.governance` (validate/review entries), and `provides.samples`. It deliberately does **not**
route the engine through `provides` — the install machinery has no script channel — that is the
bootstrap's job (separate spec). The manifest is a static artifact validated against adev's manifest
schema.

## System Constitution Reference

- **Principle:** "Honor the install-channel constraint." — `provides.*` carries only SKILL.md + recognized domain files + governance entries + samples; the engine is never smuggled through it.
- **Principle:** "No publishing by agents." — the manifest declares `version`/`requires`; bumping/tagging/releasing is a human-approval boundary.

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| Manifest scaffold | `name`, `version`, `description`, `requires.adev` | small |
| `provides.skills` | wire `migrate-bootstrap` + `migrate-orchestrate` (SKILL.md source dirs) | small |
| `provides.domain-profile` | wire the `data-migration` profile dir, `extends: data-engineering` | small |
| `provides.governance` | wire the migration validate/review entries (e.g. a migration-readiness check) | medium |
| `provides.samples` | wire golden sample(s) (e.g. the fixture's reference phase contract) | small |
| Tests | manifest-schema validation; install dry-run; **fixture-target** | medium |

## Acceptance Criteria

- [ ] The manifest validates against adev's extension-manifest schema (`name` kebab-case, semver `version`, `requires.adev`).
- [ ] `provides.skills` wires both skills' SKILL.md; `provides.domain-profile` wires the `data-migration` profile with `extends: data-engineering`; `provides.governance` wires the migration governance entries; `provides.samples` wires at least one sample.
- [ ] The engine is **not** present in any `provides.*` block (it is delivered by `bin/install-engine.sh`) — verified by inspection/test.
- [ ] `adev extension install <local-path>` of this manifest succeeds and merges skills + domain + governance + samples without error or warning.
- [ ] `installed_extensions` is stamped in the consumer's `manifest.yaml` after install.
- [ ] The wired `provides.governance` entries are **read-only reviewers / quality-gates** (no side-effecting shell/network commands) — documented so install does not expand a consumer's attack surface.
- [ ] **Fixture-target (charter contract):** installing this manifest into the `adev-migrations-eval` fixture merges the two skills + the `data-migration` domain profile + governance, leaving the fixture's `.context-index/` correctly wired.
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- The migration-skills SKILL.md files, the `data-migration` domain profile, and the governance entries exist (their modules built).
- Validation runs against adev's manifest + `provides.*` schema.

## Behaviors

- **When** `adev extension install` reads the manifest, **then** it copies the two SKILL.md files, the recognized domain-profile files, the governance entries, and the samples into the consumer's `.context-index/` per channel.
- **When** the manifest is inspected, **then** no `provides.*` entry references the engine scripts (they ride the bootstrap).
- **When** `version`/`requires.adev` are read, **then** they are valid semver / a satisfiable adev range.

## Postconditions

- A consumer that runs `adev extension install` has both skills registered, the `data-migration` domain installed, governance merged, and samples present — but NOT yet the engine (bootstrap is the next step, documented).

## Error Cases

| Condition | Expected Behavior | Error Code |
|-----------|-------------------|------------|
| Manifest fails schema (bad name/version/provides) | Install rejects | (schema error) |
| `provides` references a script payload | Flagged in review (unsupported channel) | (review finding) |
| `requires.adev` unsatisfiable | Install warns/blocks | (version-check) |
