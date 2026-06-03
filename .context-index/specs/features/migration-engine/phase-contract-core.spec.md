# Live Spec: Phase-Contract Core — loader, validator, and path-safety

<!-- Live Spec within the migration-engine charter.
     Parent Charter: .context-index/specs/features/migration-engine/charter.md -->

---
charter: migration-engine
kind: behavioral
status: review-pending
risk_level: medium
milestone: v1
revision: 1
charter-revision: 2
created: 2026-06-03
updated: 2026-06-03
---

## Behavioral Contract

This spec defines the **single entry point every engine CLI loads through**: parsing and validating
the `migration-phases.yaml` **phase contract**, normalizing it into an in-memory object, and the
shared **path-safety guard** that screens every contract/log/argument path before any filesystem
read. The contract is the sole declaration of a project's entity types, their ordered phase enums,
each phase's source-of-truth probe, and the `(entity_type, phase) → driver` binding the
orchestrator resolves. Loading is **read-only** and **fails fast** with a named error code on any
malformed contract, so downstream CLIs (`next_action`, `phase_ready`, …) can assume a valid,
normalized contract. It also pins the **`migration-phases@1`** schema and ships a reference contract
authored for the `adev-migrations-eval` fixture (legacy → dbt+DuckDB) as the canonical test case.

### The `migration-phases@1` contract shape (normative)

```yaml
schema: migration-phases@1
entity_types:
  <entity_type_name>:                 # e.g. ingestion_pipeline, transformation_pipeline
    phases:                           # ORDERED list; list order IS the phase enum order
      - name: <PHASE_NAME>            # UPPER_SNAKE, unique within the entity type
        probe:                        # OPTIONAL source-of-truth check ("is this phase reached?")
          kind: cli                   # cli | none
          command: ["<argv>", "..."]  # argv; tokens {entity},{slug},{entity_type} are substituted
          reached_when: exit_zero     # exit_zero | stdout_json_true
        driver:                       # REQUIRED — the (entity_type,phase) binding
          name: <driver_name>
          kind: cli                   # cli | command | specialist | adev-skill | adev-pipeline
          command: ["<argv>", "..."]  # argv with the same token substitution
dependencies:                         # OPTIONAL — cross-entity readiness gating
  default_required_upstream_phase: <PHASE_NAME>   # phase an upstream must reach to unblock a downstream
```

The loader normalizes this into: `{schema, entity_types: {<name>: {phases: [{name, index, probe?, driver}]}}, dependencies}`,
assigning each phase a zero-based `index` from list position. The `SKILL_BY_PHASE` map consumed by
`next_action` is `{(entity_type, phase_name): driver}` projected from the normalized phases. The
contract carries **no** vendor, source-system, cloud, or target-framework terms (Principle 3).

## System Constitution Reference

- **Principle:** "Delegation-only orchestration … exactly one driver per `(entity_type, phase)` or `UNRESOLVED`." — The loader builds `SKILL_BY_PHASE` and enforces that every phase declares a valid `driver`; `UNRESOLVED` is a *runtime* resolution outcome, never a contract value, so the contract must bind a concrete `driver.kind`.
- **Principle:** "Backend- and tooling-agnostic by contract." — The contract is the only place phases/probes/drivers are declared; the validator rejects nothing on vendor grounds because there are no vendor concepts in the format.
- **Principle:** "Fail visibly, never silently." — Every validation failure is a distinct named error code + non-zero exit; a partially valid contract is never half-accepted.
- **Principle:** "Path safety — validate every path is a project-root descendant; reject `..`, absolute escapes, and unresolved symlinks." — Realized by the shared path-safety guard this spec defines.

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| Schema doc | Document the `migration-phases@1` format (fields, allowed values) | small |
| Loader | Parse YAML → normalized contract object with per-phase `index`; read-only | medium |
| Validator | Enforce all rules below, each with its named error code + exit 2 | medium |
| Path-safety guard | Shared util: resolve + assert project-root containment; reject `..`/absolute/symlink escape | small |
| Reference contract | Author `migration-phases.yaml` for the `adev-migrations-eval` fixture (legacy → dbt) | small |
| Tests | Synthetic valid + one per invalid case; path-safety cases; **fixture-target load+validate** | medium |

## Visual Expectations

Not applicable — this is a CLI/library capability with no UI.

## Acceptance Criteria

- [ ] The `migration-phases@1` schema is documented with every field and its allowed values.
- [ ] The loader returns the normalized object (entity types → ordered phases with `index`, probe, driver; plus `dependencies`) for a valid contract and performs **no writes**.
- [ ] The loader projects a correct `SKILL_BY_PHASE` map `{(entity_type, phase): driver}`.
- [ ] Each error case below produces its exact named code on stderr and exit 2, writing nothing.
- [ ] The path-safety guard rejects `..` components, absolute paths outside the project root, and symlink escapes with `PATH_ESCAPE:<path>` **before** any file read.
- [ ] `validate` emits a structured JSON summary `{schema, entity_types:[{name, phase_count}], driver_kinds:{<kind>:<count>}, ok:true}` on success.
- [ ] **Fixture-target (charter contract):** the reference `migration-phases.yaml` authored for `adev-migrations-eval` (legacy → dbt) loads and validates clean through this loader/validator, and its `SKILL_BY_PHASE` projection contains the fixture's expected `(entity_type, phase)` driver bindings.
- [ ] Unit tests cover a valid contract, each invalid case (synthetic), every path-safety case, and the fixture-target check.
- [ ] All quality gates pass (`pytest -q`, `ruff check .`); no constitutional violations.

## Preconditions

- The project root is resolvable (the directory containing `.context-index/`).
- A contract path (default `contracts/migration-phases.yaml`, overridable) is supplied to the loader.
- Loading and validation are **read-only**: no lifecycle log, backend, or filesystem mutation occurs.

## Behaviors

- **When** `load` is given a contract whose top level satisfies `migration-phases@1`, **then** it returns the normalized contract object (each entity type's phases carrying a zero-based `index`, optional `probe`, and required `driver`) and exits 0.
- **When** the contract is missing the `schema` key or its value is not `migration-phases@1`, **then** load fails with `UNSUPPORTED_SCHEMA_VERSION:<found-or-absent>` and exit 2, returning nothing.
- **When** `entity_types` is absent or empty, **then** load fails with `NO_ENTITY_TYPES` and exit 2.
- **When** an entity type's `phases` list is missing or empty, **then** load fails with `EMPTY_PHASE_LIST:<entity_type>` and exit 2.
- **When** two phases within one entity type share a `name`, **then** load fails with `DUPLICATE_PHASE_NAME:<entity_type>:<name>` and exit 2.
- **When** a phase `name` does not match `^[A-Z][A-Z0-9_]*$`, **then** load fails with `INVALID_PHASE_NAME:<entity_type>:<name>` and exit 2.
- **When** a phase has no `driver`, **then** load fails with `MISSING_DRIVER:<entity_type>:<phase>` and exit 2.
- **When** a phase's `driver.kind` is not one of `{cli, command, specialist, adev-skill, adev-pipeline}` (note: `UNRESOLVED` is not a legal contract value), **then** load fails with `INVALID_DRIVER_KIND:<entity_type>:<phase>:<kind>` and exit 2.
- **When** a present `probe.kind` is not one of `{cli, none}`, or `probe.reached_when` is not one of `{exit_zero, stdout_json_true}`, **then** load fails with `INVALID_PROBE:<entity_type>:<phase>` and exit 2.
- **When** `dependencies.default_required_upstream_phase` names a phase that exists in no entity type, **then** load fails with `UNKNOWN_GATE_PHASE:<phase>` and exit 2.
- **When** any path argument (contract path, and any log/output path the guard is asked to screen) resolves outside the project root, contains a `..` component, or traverses a symlink that escapes the root, **then** the path-safety guard fails with `PATH_ESCAPE:<path>` and exit 2 **before** opening the file.
- **When** `validate` is run on a valid contract, **then** it prints the structured JSON summary and exits 0.

## Postconditions

- On success, a normalized, validated contract object is available to all other engine CLIs, and `SKILL_BY_PHASE` is derivable from it; the filesystem is unchanged.
- On any failure, exactly one named error code is emitted to stderr, the process exits 2, and no partial object or file output is produced.

## Error Cases

| Condition | Expected Behavior | Error Code |
|-----------|-------------------|------------|
| Missing/unsupported `schema` | Fail fast, no output | `UNSUPPORTED_SCHEMA_VERSION` (exit 2) |
| `entity_types` absent/empty | Fail fast | `NO_ENTITY_TYPES` (exit 2) |
| Entity type with empty `phases` | Fail fast | `EMPTY_PHASE_LIST` (exit 2) |
| Duplicate phase name in a type | Fail fast | `DUPLICATE_PHASE_NAME` (exit 2) |
| Phase name not UPPER_SNAKE | Fail fast | `INVALID_PHASE_NAME` (exit 2) |
| Phase missing `driver` | Fail fast | `MISSING_DRIVER` (exit 2) |
| `driver.kind` not in allowed set | Fail fast | `INVALID_DRIVER_KIND` (exit 2) |
| Malformed `probe` block | Fail fast | `INVALID_PROBE` (exit 2) |
| Gate phase not found in any type | Fail fast | `UNKNOWN_GATE_PHASE` (exit 2) |
| Path escapes project root | Reject before read | `PATH_ESCAPE` (exit 2) |
| Unreadable / malformed YAML | Fail fast with parse location | `CONTRACT_PARSE_ERROR` (exit 2) |
