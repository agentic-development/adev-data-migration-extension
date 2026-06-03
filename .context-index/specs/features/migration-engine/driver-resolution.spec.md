# Live Spec: Driver Resolution — next_action

<!-- Live Spec within the migration-engine charter.
     Parent Charter: .context-index/specs/features/migration-engine/charter.md -->

---
charter: migration-engine
kind: behavioral
status: review-pending
risk_level: medium
milestone: v1
revision: 1
charter-revision: 3
created: 2026-06-03
updated: 2026-06-03
---

## Behavioral Contract

This spec defines **`next_action`**, the per-entity resolver the orchestrator calls each turn to ask
"what is this entity's next phase, and who drives it?" It reads the entity's current phase
(`get_phase`), computes the contract's successor phase, resolves the driver bound to
`(entity_type, next_phase)` via the `SKILL_BY_PHASE` projection, and returns
`{entity, current_phase, next_phase, driver, driver_kind, command}` with the `command` argv
token-substituted for the entity. It is **read-only** and recomputes from disk every call (no
memory). It **never invents a driver**: an unbound phase resolves to `UNRESOLVED` and a hard-stop.

## System Constitution Reference

- **Principle:** "Delegation-only orchestration … exactly one driver per `(entity_type, phase)` or `UNRESOLVED` (a hard-stop); it never invents a fallback." — `next_action` is where that resolution happens; `UNRESOLVED` → exit 3.
- **Principle:** "Disk + backend are the only truth." — current phase is read fresh via `get_phase` each call; no cached state.
- **Principle:** "Credentials by name only" + SEC-1 (review) — entity-id values are charset-validated before substitution into `command` argv, and substitution is positional into the argv list (never shell-interpolated).
- **Principle:** "Fail visibly, never silently."

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| Successor computation | From current phase + contract ordered enum, derive next phase / terminal | small |
| Driver resolution | Project `SKILL_BY_PHASE`, look up `(entity_type, next_phase)`; `UNRESOLVED` path | small |
| Token substitution | Charset-validate entity id, substitute `{entity}`/`{slug}`/`{entity_type}` into argv | small |
| `next_action` CLI | Wire reads + resolution into the JSON result + exit codes | medium |
| Tests | successor/terminal/unknown/unresolved cases; substitution safety; **fixture-target** | medium |

## Visual Expectations

Not applicable — CLI/library capability, no UI.

## Acceptance Criteria

- [ ] `next_action` returns `{entity, current_phase, next_phase, driver, driver_kind, command}` for an entity with a bound next phase, exit 0.
- [ ] An entity at `P_UNKNOWN` resolves `next_phase` to the first phase of its type's enum.
- [ ] An entity at the terminal (last) phase returns `{terminal:true, next_phase:null}` exit 0.
- [ ] An unbound `(entity_type, next_phase)` returns `driver_kind: UNRESOLVED` and exit 3 — no fabricated driver.
- [ ] `command` in the result has `{entity}`/`{slug}`/`{entity_type}` substituted positionally into the argv list; the entity id is rejected (`INVALID_ENTITY_ID`) if it does not match `^[a-z0-9_\-]+$`.
- [ ] Reads are fresh every call (no persisted resolver state); two calls with no intervening stamp return identical results.
- [ ] **Fixture-target (charter contract):** `next_action` over a fixture entity (e.g. `transformation_pipeline:order_summary` at a known phase) using the `adev-migrations-eval` reference contract returns the contract's expected driver + kind.
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- The phase contract loads cleanly (phase-contract-core) and `get_phase` is available (lifecycle-log-and-phase-reads).
- `next_action` performs no writes.

## Behaviors

- **When** `next_action` is given an entity at phase `P` whose type's enum has a successor `P'`, and `SKILL_BY_PHASE` binds `(type, P')` to a driver, **then** it returns `{current_phase:P, next_phase:P', driver, driver_kind, command}` (command token-substituted) and exit 0.
- **When** the entity has no stamped phase (`P_UNKNOWN`), **then** `next_phase` is the first phase in the type's ordered enum.
- **When** the entity is at the terminal phase, **then** it returns `{terminal:true, current_phase, next_phase:null}` and exit 0 (nothing to dispatch).
- **When** `(entity_type, next_phase)` has no `SKILL_BY_PHASE` binding, **then** it returns `driver_kind: UNRESOLVED` for that tuple and exit 3, naming the tuple — it never substitutes a fallback driver.
- **When** the entity id does not match `^[a-z0-9_\-]+$`, **then** it fails with `INVALID_ENTITY_ID:<id>` and exit 2 before any substitution.
- **When** the entity's `entity_type` is absent from the contract, **then** it fails with `UNKNOWN_ENTITY_TYPE:<entity_type>` and exit 2.
- **When** called twice with no intervening `stamp`, **then** both calls return byte-identical results (idempotent read).

## Postconditions

- The filesystem is unchanged (read-only).
- The returned `command` is a list of strings with all tokens resolved; no `{...}` placeholder remains.
- On `UNRESOLVED`, exit code is 3 (distinct from 2=tool-error and 0=success) so callers can branch.

## Error Cases

| Condition | Expected Behavior | Error Code / Exit |
|-----------|-------------------|-------------------|
| `(entity_type, next_phase)` unbound | Return `UNRESOLVED`, hard-stop | exit 3 |
| Entity id not `^[a-z0-9_\-]+$` | Fail before substitution | `INVALID_ENTITY_ID` (exit 2) |
| Entity type absent from contract | Fail fast | `UNKNOWN_ENTITY_TYPE` (exit 2) |
| Contract fails to load | Delegate to loader's named error | (loader code, exit 2) |
| Log path escape | Reject before read | `PATH_ESCAPE` (exit 2) |
