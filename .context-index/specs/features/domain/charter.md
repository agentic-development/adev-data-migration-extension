---
status: approved
kind: feature
domain: software
revision: 2
updated: 2026-06-03
---

# Feature Charter: domain

## Business Intent

domain is the **migration domain profile** the extension ships — the set of adev-recognized domain
files that `adev extension install` merges into a consumer's `.context-index/domains/data-migration/`.
It gives a consuming migration project migration-aware **charter/spec templates**, a **`reviewers.yaml`**
(so review-gate severity stamping works out of the box — the gap the dogfooding surfaced), **gates**,
and **verification/test config**, all extending adev's bundled `data-engineering` profile. It is what
makes a fresh consumer project "speak migration" the moment the extension is installed.

## Scope and Boundaries

### In Scope

- The **adev-recognized domain files** (only these are copied by `adev extension install`):
  `charter-template.md`, `spec-template.md`, `reviewers.yaml`, `gates.yaml`, `verification.yaml`,
  `gate-config.yaml`, `test-config.yaml` — tuned for data-pipeline migrations and extending
  `data-engineering`. (`domain.yaml`, which carries `extends: data-engineering`, is **auto-generated
  by `adev extension install`** — it is NOT one of the hand-authored shipped files this module owns.)
- **Note on this charter's own `domain: software` frontmatter:** that field selects the charter/spec
  *template* used to author THIS module (a software module of the extension repo). It is distinct from
  the profile this module *defines*, which sets `extends: data-engineering` for consumers.
- A **migration charter template** (entity types, source/target frameworks, lineage, phase-contract
  pointer) and a **migration spec template** (per-entity / per-phase behavior, fixture-target slot).
- A **`reviewers.yaml`** declaring migration reviewers — including a reviewer that checks the cross-spec
  seams this project's own dogfooding found valuable (interface-shape mismatches, error-code taxonomy
  collisions, `shell=False` execution, contract-vs-interface representability).
- **`gates.yaml`** / **`verification.yaml`** / **`gate-config.yaml`** / **`test-config.yaml`** with
  migration-appropriate quality gates, output verification, and test tooling.

### Out of Scope

- The install/merge mechanism and `adev-extension.yaml` wiring (`extension-packaging`).
- The engine, skills, and backends (other modules) — the profile references them but does not contain them.
- adev's own domain-resolution machinery (consumed, not modified).

### Dependencies

| Dependency | Type | Description |
|-----------|------|-------------|
| adev `data-engineering` domain | shared profile | This profile sets `extends: data-engineering`. |
| adev domain-config schema | shared | The recognized-filenames set + governance schema the files must satisfy. |
| extension-packaging | internal module | Declares this profile under `provides.domain-profile`. |

## Domain Model

### Entities

| Entity | Description | Key Attributes |
|--------|-------------|----------------|
| DomainProfile | The shipped `data-migration` profile | `name`, `extends: data-engineering`, recognized files |
| DomainFile | One recognized adev domain file | `filename`, role (template / reviewers / gates / verification / config) |
| MigrationReviewer | A reviewer declared in `reviewers.yaml` | `id`, `dispatch`, `profile`, `severity_cap`, prompt |

### Relationships

- A **DomainProfile** is the set of **DomainFiles**; `adev extension install` copies only the
  recognized filenames into `.context-index/domains/data-migration/` and writes `domain.yaml` with
  `extends: data-engineering`.

### Invariants

- **Only recognized filenames are shippable** (per the install-channel constraint); anything else in
  the profile dir is ignored by `adev extension install`.
- The profile **extends `data-engineering`**, not `software` — migrations are a data-engineering
  specialization.
- The shipped `reviewers.yaml` **must** make severity stamping work (no `DOMAIN_CONFIG_DEGRADED` for a
  consumer) — the concrete fix for the dogfooding gap.

## Capability Map

| Capability | Description | Priority | Milestone | Status |
|-----------|-------------|----------|-----------|--------|
| Migration charter template | `charter-template.md` for migration modules | must-have | v1 | review-passed |
| Migration spec template | `spec-template.md` for per-entity/per-phase specs, with a fixture-target slot | must-have | v1 | review-passed |
| Migration `reviewers.yaml` | reviewers incl. a cross-spec-seam checker (emitting e.g. `INTERFACE_SHAPE_MISMATCH`, `ERROR_CODE_COLLISION`); valid severity stamping (no consumer `DOMAIN_CONFIG_DEGRADED`) | must-have | v1 | review-passed |
| Quality gates + verification | `gates.yaml` + `verification.yaml` for migration outputs | must-have | v1 | review-passed |
| Gate/test config | `gate-config.yaml` + `test-config.yaml` (exclusions, permitted tools) | should-have | v1 | review-passed |

## Deferred Capabilities

| Capability | Reason | Target Milestone | Depends On |
|-----------|--------|------------------|------------|
| Per-target-framework template variants (dbt / Airflow / …) | Ship one generic migration template first | v2 | Migration spec template |

## Interface Contracts

### Exposed APIs

| Interface | Type | Description |
|-----------|------|-------------|
| `data-migration` domain profile | adev domain-profile | The recognized files copied into a consumer's `.context-index/domains/data-migration/`. |
| `reviewers.yaml` | governance config | Migration reviewers a consumer's `/adev:review-specs` loads. |

### Consumed APIs

| Interface | Source Module | Description |
|-----------|---------------|-------------|
| `data-engineering` domain | adev (shared) | Parent profile this one extends. |
| adev domain-config schema | adev (shared) | The schema the recognized files must validate against. |

## Quality Attributes

| Attribute | Requirement |
|-----------|-------------|
| Install-correctness | All recognized files validate against adev's domain-config schema; `adev extension install` copies them without warning. |
| Severity-correctness | A consumer running `/adev:review-specs` with this profile gets stamped severities (no `DOMAIN_CONFIG_DEGRADED`). |
| Portability | No project-specific (source-system / cloud / target-framework) content baked into the templates. |
| **Fixture-target verification (charter-level, inherited by ALL specs)** | **Every Live Spec MUST verify against the `adev-migrations-eval` fixture** (`fixtures/adev-migrations-eval`) — e.g. installing the profile into the fixture yields a clean domain resolution and the migration charter/spec templates render for a fixture entity. Non-negotiable; propagated by `/adev:specify` + `/adev:plan`. |
