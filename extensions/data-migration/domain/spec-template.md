# Live Spec: {{ spec_title }}

<!-- Per-entity / per-phase Live Spec within the {{ module_name }} migration charter.
     This defines a specific behavioral contract that drives implementation and testing for
     one entity (or entity type) moving through one migration phase.
     Parent Charter: .context-index/specs/features/{{ module_name }}/charter.md

     Migration-shaped but VENDOR-NEUTRAL: fill the {{ placeholders }} with your project's
     entity, phase, source system, and target framework. Do not bake a specific vendor
     (cloud, source tech, orchestration tool) into the spec prose. -->

---
charter: {{ module_name }}
status: draft  <!-- draft | review-pending | review-passed | review-blocked | implemented | validated -->
risk_level: medium  <!-- high | medium | low. Used by governance risk policies. -->
milestone:        <!-- optional — milestone from charter capability map, or explicit override (e.g., v1, v2, mvp) -->
revision: 1
charter-revision: 1
created: {{ date }}
updated: {{ date }}
# Migration coordinates — which entity type and phase this spec governs.
entity_type: {{ entity_type }}
phase: {{ phase }}
---

<!-- # tracker-ref: -->

## Behavioral Contract

<!-- One-paragraph summary: what does the {{ phase }} phase do for a {{ entity_type }} entity,
     and what does "done" mean (the source-of-truth probe that must hold)? -->

## System Constitution Reference

<!-- Which constitutional principles are most relevant to this phase's spec. -->

- **Principle:** "{{ principle_text }}" — Applies because ...
- ...

## Entity and Phase

<!-- The migration coordinates this spec governs. The phase MUST be a declared phase of this
     entity type in contracts/migration-phases.yaml. -->

| Field | Value |
|-------|-------|
| Entity Type | {{ entity_type }} |
| Phase | {{ phase }} |
| Driver (from SKILL_BY_PHASE) | {{ driver }} |
| Source-of-truth probe | {{ probe }} |
| Upstream readiness required | {{ upstream_phase_required }} |

## Actionable Task Map

<!-- A preliminary breakdown. /adev:plan refines this into a detailed plan after review. -->

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| ... | ... | small / medium / large |

## Acceptance Criteria

<!-- Checkboxes for each verifiable criterion. The Fixture-Target criterion below is
     REQUIRED for every spec under this charter. -->

- [ ] {{ entity }} reaches phase {{ phase }} and its source-of-truth probe holds.
- [ ] **Fixture-Target:** the behavior round-trips on a fixture entity (see Fixture-Target section).

## Preconditions

<!-- What must hold before this phase runs: upstream entities reached the required phase,
     source artifacts available, target location writable. -->

## Behaviors

<!-- "When X, then Y." Concrete, testable statements about the phase's effect on the entity. -->

- **When** {{ entity }} enters phase {{ phase }} with upstreams satisfied, **then** ...
- **When** the source-of-truth probe already holds, **then** the phase is a no-op (idempotent re-run).
- **When** an upstream has not reached the required phase, **then** the entity is recorded as blocked (fail visibly, never silently).

## Postconditions

<!-- What is guaranteed true after the phase completes: artifacts generated, lifecycle stamped,
     probe holds, parity within tolerance. -->

## Error Cases

| Condition | Failure Mode | Recovery Action | Error Code |
|-----------|--------------|-----------------|------------|
| Driver for ({{ entity_type }}, {{ phase }}) unresolved | Hard-stop (never invent a fallback) | Fix SKILL_BY_PHASE map | UNKNOWN_DRIVER |
| Upstream not at required phase | Entity blocked, recorded | Advance upstream first | PHASE_BLOCKED |
| Source-of-truth probe fails after run | Phase not marked reached | Investigate target artifact | PROBE_FAILED |

## Data Quality / Parity Expectations

<!-- The parity tolerance defining a successful migration of this entity: row counts, schema,
     value-level comparison between source output and migrated target output. -->

## Output Schema

<!-- Column definitions, types, nullability, primary/partition keys of the migrated target. -->

## Fixture-Target

<!-- CHARTER CONTRACT — REQUIRED in every spec under this charter (do not delete).
     Verify this spec's behavior against the project's migration eval fixture, proving it
     round-trips on at least one real fixture entity. Name the fixture entity and assert the
     observable outcome. Vendor-neutral: reference the fixture by path, not by a vendor name. -->

- **Eval fixture:** `fixtures/{{ eval_fixture }}/`
- **Fixture entity:** `{{ fixture_entity }}` (e.g. `{{ entity_type }}:{{ fixture_entity_slug }}`)
- **Assertion:** running this phase against the fixture entity yields {{ expected_outcome }}
  (e.g. the source-of-truth probe holds; generated artifact matches the expected output within
  the parity tolerance).
- The fixture-target check runs in CI as part of this spec's test suite.
