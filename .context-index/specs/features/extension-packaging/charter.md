---
status: approved
kind: feature
domain: software
revision: 2
updated: 2026-06-03
---

# Feature Charter: extension-packaging

## Business Intent

extension-packaging **assembles the distributable** — it turns the other modules (engine, skills,
domain, backends) into an installable adev extension. It owns the `adev-extension.yaml` manifest that
wires skills + domain-profile + governance + samples through the only channels `adev extension install`
supports, and the `bin/install-engine.sh` bootstrap that delivers the engine (which the install
machinery has no channel for) into a consumer's `.context-index/scripts/`. It is the seam between "the
extension's source modules" and "what a consumer actually installs and runs."

## Scope and Boundaries

### In Scope

- **`adev-extension.yaml`** manifest: `name`, `version`, `requires.adev`, and `provides` wiring the
  two skills (`provides.skills`), the migration domain profile (`provides.domain-profile`, extends
  `data-engineering`), governance entries (`provides.governance`), and golden samples
  (`provides.samples`).
- **`bin/install-engine.sh`**: the out-of-band bootstrap that copies the state-machine engine +
  `contracts/migration-phases.yaml` template into a consumer's `.context-index/scripts/` (the install
  machinery copies no arbitrary scripts — this closes that gap).
- The **two-step install contract** (`adev extension install` + `bin/install-engine.sh`) and its docs.
- **Install / bootstrap / extension-points documentation** and a worked-example pointer to the
  `adev-migrations-eval` fixture.

### Out of Scope

- The *content* of the skills / domain / engine / backends (owned by their modules) — this module only
  references and wires them.
- **Publishing / releasing** the extension (version bump + tag) — a human-approval boundary, not an
  agent action.
- adev's install machinery itself (consumed as-is; its constraints are honored, not changed).

### Dependencies

| Dependency | Type | Description |
|-----------|------|-------------|
| migration-skills | internal module | Provides the `SKILL.md` files wired under `provides.skills`. |
| domain | internal module | Provides the domain profile wired under `provides.domain-profile`. |
| migration-engine | internal module | The engine `bin/install-engine.sh` delivers; the phase-contract template. |
| task-backends | internal module | Engine dependency delivered alongside the engine. |
| adev extension-install machinery | adev (shared) | The `provides.*` channels + manifest schema this module must satisfy. |

## Domain Model

### Entities

| Entity | Description | Key Attributes |
|--------|-------------|----------------|
| ExtensionManifest | `adev-extension.yaml` | `name`, `version`, `requires`, `provides{skills,domain-profile,governance,samples}` |
| EngineBootstrap | `bin/install-engine.sh` | source engine dir, consumer `.context-index/scripts/` target, idempotent copy |
| InstallContract | The documented two-step install | `adev extension install` + `bin/install-engine.sh` |

### Relationships

- The **ExtensionManifest** references the **other modules' shippable surfaces** through `provides.*`;
  the **EngineBootstrap** delivers what `provides.*` cannot (the engine scripts).
- Together they form the **InstallContract** a consumer follows.

### Invariants

- **Honor the install-channel constraint.** `provides.*` carries only what `adev extension install`
  copies (SKILL.md, recognized domain files, governance entries, samples); the engine is delivered by
  `bin/install-engine.sh`, never smuggled through `provides`.
- **Idempotent bootstrap.** Re-running `bin/install-engine.sh` is safe (no duplication, no clobber of
  consumer edits outside the engine dir); paths are project-root-contained.
- **No publishing by agents.** Version/tag/release is a human-approval boundary.

## Capability Map

| Capability | Description | Priority | Milestone | Status |
|-----------|-------------|----------|-----------|--------|
| `adev-extension.yaml` manifest | Valid manifest wiring skills + domain-profile + governance + samples | must-have | v1 | review-passed |
| `bin/install-engine.sh` bootstrap | Idempotent, path-safe copy of engine + phase-contract template into a consumer | must-have | v1 | review-passed |
| Two-step install contract + docs | Document `adev extension install` + bootstrap; extension-points guide | must-have | v1 | review-passed |
| Golden samples | Curated sample(s) wired via `provides.samples` (e.g. the fixture's phase contract) | should-have | v1 | review-passed |
| Worked example | End-to-end install + run against `adev-migrations-eval` | should-have | v1 | review-passed |

## Deferred Capabilities

| Capability | Reason | Target Milestone | Depends On |
|-----------|--------|------------------|------------|
| npm/git packaging for `adev extension install <npm\|git>` | Local-path install proves the contract first | v2 | manifest + bootstrap |
| Automated release pipeline | Publishing is a human-approval boundary for v1 | v2 | — |

## Interface Contracts

### Exposed APIs

| Interface | Type | Description |
|-----------|------|-------------|
| `adev-extension.yaml` | extension manifest | The `provides.*` wiring `adev extension install` consumes. |
| `bin/install-engine.sh` | bootstrap script | Delivers the engine into a consumer's `.context-index/scripts/`. |
| install/bootstrap/extension-points docs | documentation | How a consumer installs, bootstraps, and supplies drivers. |

### Consumed APIs

| Interface | Source Module | Description |
|-----------|---------------|-------------|
| `provides.*` channels + manifest schema | adev (shared) | What the manifest may declare and how install merges it. |
| skills / domain / engine surfaces | other modules | The shippable artifacts this manifest references. |

## Quality Attributes

| Attribute | Requirement |
|-----------|-------------|
| Install-correctness | `adev extension install` of this manifest succeeds and merges skills + domain + governance + samples without error. |
| Bootstrap-correctness | `bin/install-engine.sh` delivers a runnable engine into a consumer; re-runs are idempotent and path-safe. |
| Documentation completeness | A new project can install + bootstrap + supply drivers from the docs alone. |
| Security | Bootstrap rejects path escapes; no secrets in the manifest; credentials by name in docs. |
| **Fixture-target verification (charter-level, inherited by ALL specs)** | **Every Live Spec MUST verify against the `adev-migrations-eval` fixture** (`fixtures/adev-migrations-eval`) — e.g. installing the extension + running `bin/install-engine.sh` into the fixture yields a runnable engine + wired skills/domain. Non-negotiable; propagated by `/adev:specify` + `/adev:plan`. |
