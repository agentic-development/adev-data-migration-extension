---
status: draft
revision: 1
updated: {{ date }}
# Bootstrap wiring read by /migrate-bootstrap (bootstrap_cli.py): point at YOUR
# enumerate + lineage driver factories ("module:function" in an importable
# migration_drivers/ package) and the migration task backend. Keep `backend`
# DISTINCT from the adev project's own task board when any phase driver is
# kind: pipeline (the adev lifecycle would otherwise clobber the registry).
bootstrap:
  enumerate_driver: "migration_drivers.{{ drivers_module }}:make_enumerate_driver"
  lineage_driver: "migration_drivers.{{ drivers_module }}:make_lineage_driver"
  backend: { backend: {{ task_backend }} }
---

# Migration Charter: {{ module_name }}

<!-- Feature Charter for the {{ module_name }} migration module.
     This defines WHAT is being migrated and the boundaries of the migration, not HOW it
     is executed phase-by-phase. Per-entity / per-phase Live Specs within this charter
     define the specific behavioral contracts the orchestrator drives.

     This template is migration-shaped but VENDOR-NEUTRAL: fill the {{ placeholders }}
     with your project's source system, target framework, and task backend. Do not bake a
     specific vendor (cloud, source tech, orchestration tool) into the charter prose. -->

<!-- # tracker-ref: -->

## Business Intent

<!-- Why does this migration exist? What is the end state, and which business
     capabilities depend on the migrated pipelines being correct and complete? -->

## Scope and Boundaries

<!-- Which source pipelines / datasets / models are being migrated, and to what target?
     State explicitly what is migrated as-is vs. re-modelled vs. dropped. -->

### In Scope

### Out of Scope

## Migration Overview

<!-- One-paragraph description of the migration: from {{ source_system }} to
     {{ target_framework }}, coordinated by the orchestrator over the phase contract. -->

| Aspect | Value |
|--------|-------|
| Source System | {{ source_system }} |
| Target Framework | {{ target_framework }} |
| Task Backend | {{ task_backend }} |
| Phase Contract | `contracts/migration-phases.yaml` |

## Entity Types

<!-- The kinds of things being migrated (e.g. a transformation pipeline, an ingestion job,
     a published dataset). Each entity type declares the ordered phases it moves through;
     those phases MUST match the entity_types[].phases in the phase contract. Keep names
     neutral — do not encode a specific engine or framework in the type name. -->

| Entity Type | Description | Migration Phases (from phase contract) |
|-------------|-------------|----------------------------------------|
| {{ entity_type }} | ... | {{ phase_a }} -> {{ phase_b }} -> {{ phase_c }} |

### Source

<!-- Where the entities of each type are enumerated from in {{ source_system }}.
     Describe the enumeration surface neutrally (an inventory, an API, a manifest) and the
     extension point that performs source enumeration — never a hardcoded vendor SDK. -->

| Entity Type | Source Surface | Enumeration Extension Point |
|-------------|----------------|-----------------------------|
| {{ entity_type }} | ... | ... |

### Target Framework

<!-- The shape each entity takes in {{ target_framework }} after migration: the artifact(s)
     generated and where they land. Keep this neutral — name the artifact kind (model,
     transform, job definition), not a specific product. -->

| Entity Type | Target Artifact | Generation Extension Point |
|-------------|-----------------|----------------------------|
| {{ entity_type }} | ... | ... |

## Domain Model

<!-- Key migration entities and their relationships within this module. -->

### Entities

| Entity | Description | Key Attributes |
|--------|-------------|----------------|
| {{ entity }} | ... | slug, entity_type, current_phase |

### Relationships

<!-- Upstream/downstream dependencies between entities (drives the migration frontier:
     an entity is ready for a phase only once its upstreams reached the required phase). -->

- ...

### Invariants

<!-- Rules that must always hold across the migration. -->

- An entity never advances to a phase whose source-of-truth probe does not hold.
- Every excluded / deferred entity is recorded (a bounded run reports exactly what it excluded).
- ...

## Capability Map

| Capability | Description | Priority | Milestone | Status |
|------------|-------------|----------|-----------|--------|

## Deferred Capabilities

<!-- Capabilities explicitly deferred to a later milestone, with structured tracking so
     /adev:status --backlog can extract them. -->

| Capability | Reason | Target Milestone | Depends On |
|-----------|--------|------------------|------------|
<!-- | Example | Manual workaround exists | v2 | — | -->

## Data Lineage

<!-- End-to-end data flow from source to migrated target. Capture the upstream -> downstream
     edges between entities; these edges define the migration frontier and the readiness gate.
     Lineage is derived through an extension point, not hardcoded to a vendor's lineage API. -->

| Downstream Entity | Upstream Entities | Lineage Derivation Extension Point |
|-------------------|-------------------|------------------------------------|
| {{ entity }} | ... | ... |

## Phase Contract

<!-- The ordered phases each entity type moves through live in the phase contract, NOT in
     this charter. This charter points at it; the orchestrator resolves the per-phase driver
     from the SKILL_BY_PHASE map and never does a phase's work itself. -->

- **Phase contract:** `contracts/migration-phases.yaml`
- **Driver resolution:** each `(entity, phase)` dispatches the named driver from `SKILL_BY_PHASE`.

## Interface Contracts

### Exposed APIs

| Interface | Type | Description |
|-----------|------|-------------|
| ... | function / event / CLI | ... |

### Consumed APIs

| Interface | Source Module | Description |
|-----------|---------------|-------------|
| ... | ... | ... |

## Quality Attributes

<!-- Measurable migration-quality targets. Parity is the headline: migrated output must match
     the source output within the stated tolerance. -->

| Attribute | Target | Measurement |
|-----------|--------|-------------|
| Output Parity | | Source vs. target output comparison |
| Completeness (entities migrated) | | Migrated / enumerated |
| Row Count Stability | | |
| Schema Drift Detection | | |
| Lineage Completeness | | Resolved upstreams / declared upstreams |

### Fixture-Target Verification

<!-- CHARTER CONTRACT (inherited by ALL specs under this charter): every spec must verify
     against the project's migration eval fixture (e.g. fixtures/<eval-fixture>/), proving the
     behavior round-trips on at least one real fixture entity. Name the fixture here; each
     spec's Fixture-Target section points back to it. -->

- **Eval fixture:** `fixtures/{{ eval_fixture }}/`
- Every spec under this charter MUST include a Fixture-Target section asserting the behavior
  on a fixture entity (see the spec template's Fixture-Target slot).

## Data Contract

<!-- Agreements between the source producers and the migrated consumers: schema guarantees,
     freshness SLAs, and the parity tolerance that defines a successful migration. -->
