# Live Spec: Driver Resolution — next_action

<!-- Live Spec within the migration-engine charter.
     Parent Charter: .context-index/specs/features/migration-engine/charter.md -->

---
charter: migration-engine
kind: behavioral
status: validated
risk_level: medium
milestone: v1
revision: 5
charter-revision: 5
created: 2026-06-03
updated: 2026-06-03
source-manifest:
  sha: "ddbd60e"
  files:
    - extensions/data-migration/engine/lifecycle_errors.py
    - extensions/data-migration/engine/next_action.py
    - extensions/data-migration/engine/tests/test_next_action.py
    - extensions/data-migration/engine/tests/test_next_action_fixture_target.py
  computed-at: "2026-06-05T12:44:48.629Z"
drift_detected: true
---

## Behavioral Contract

This spec defines **`next_action`**, the per-entity resolver the orchestrator calls each turn to ask
"what is this entity's next phase, and who drives it?" It reads the entity's current phase
(`get_phase`), computes the contract's successor phase, resolves the driver bound to
`(entity_type, next_phase)` via the `SKILL_BY_PHASE` projection, and returns a **tagged-union
result** (see below) with the `command` argv token-substituted for the entity. It is **read-only**
and recomputes from disk every call (no memory). It **never invents a driver**: an unbound phase
resolves to `unresolved` and a hard-stop.

### Result shape (tagged union — normative)

Every result carries `entity` and a `status` discriminator:

```json
{"status":"ready","entity":"<id>","current_phase":"<P|P_UNKNOWN>","next_phase":"<P'>","driver":"<name>","driver_kind":"<cli|specialist|skill|pipeline>","command":["<argv>", "..."]}
{"status":"terminal","entity":"<id>","current_phase":"<P>","next_phase":null}
{"status":"unresolved","entity":"<id>","current_phase":"<P>","next_phase":"<P'>"}   # exit 3
```

- `driver` is the driver's `name`; `driver_kind` is its `kind` (the loader's `{name, kind, command}`
  object is projected to these two output fields — an intentional rename, documented here).
- Consumers branch on `status` (never on `next_phase == null`): `ready` → dispatch; `terminal` →
  done; `unresolved` → hard-stop / surface as `no-driver`.
- **A `driver_kind: "pipeline"` ready result also carries `macro_next`** — the next un-done step in
  the **fixed adev macro chain** `["specify", "review-specs", "plan", "route", "implement", "validate"]`, computed by
  reading the entity's per-phase **macro sub-events** (`<next_phase>/specify` … `<next_phase>/implement`
  in the lifecycle log). `macro_next` is `null` when every sub-step is done — the orchestrator then
  stamps the macro phase once its probe holds. This is the resume point that lets `migrate-orchestrate`
  re-enter a partially-run macro at the correct adev step (`route` is skipped when the contract/plan
  has no routing step, advancing `macro_next` past it).

### Token substitution + execution safety (normative — SEC-DR-1)

- `{slug}` and `{entity_type}` are each validated against their charsets before substitution
  (`{slug}` → `^[a-z0-9_\-]+$`, ≤128 chars; `{entity_type}` → `^[a-z][a-z0-9_]*$` per the loader).
  `{entity}` is the compound `<entity_type>:<slug>` composed from the two already-validated parts
  (the colon is structural, not part of either charset).
- Substitution is **positional into the argv list** — each token replaces a whole/partial argv
  element by string replacement; the list is never concatenated into a single string.
- **The returned `command` MUST be executed with `shell=False`** (or the platform's non-shell exec).
  Callers (the orchestrator, and `probe_phase`) **MUST NOT** join the argv list into a string or
  pass it to a shell. This requirement is what makes positional substitution safe; without it the
  charset guard is bypassable via contract-supplied argv strings. It is stated here (the substitution
  owner) and propagated to `probe_phase` (lifecycle-log-and-phase-reads).

## System Constitution Reference

- **Principle:** "Delegation-only orchestration … exactly one driver per `(entity_type, phase)` or `UNRESOLVED` (a hard-stop); it never invents a fallback." — `next_action` is where that resolution happens; `unresolved` → exit 3.
- **Principle:** "Disk + backend are the only truth." — current phase is read fresh via `get_phase` each call; no cached state.
- **Principle:** "Credentials by name only" + **SEC-1/SEC-DR-1** — entity-id parts are charset- and length-validated before positional substitution, and the result MUST be executed `shell=False` (never shell-interpolated).
- **Principle:** "Fail visibly, never silently."

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| Successor computation | From current phase + contract ordered enum, derive next phase / terminal | small |
| Driver resolution | Project `SKILL_BY_PHASE`, look up `(entity_type, next_phase)`; `unresolved` path | small |
| Token substitution | Validate slug/entity_type charset + length, substitute positionally into argv | small |
| `next_action` CLI | Emit the tagged-union result + exit codes | medium |
| Tests | ready/terminal/unknown/unresolved; substitution + shell=False safety; **fixture-target** | medium |

## Visual Expectations

Not applicable — CLI/library capability, no UI.

## Acceptance Criteria

- [ ] `next_action` emits a tagged-union result with `entity` present in EVERY variant and a `status ∈ {ready, terminal, unresolved}` discriminator.
- [ ] `status: ready` carries `{current_phase, next_phase, driver, driver_kind, command}`; `driver`=driver name, `driver_kind`=driver kind (documented rename of the loader's `{name, kind}`).
- [ ] A `driver_kind: pipeline` ready result additionally carries `macro_next` = the next un-done step in `["specify","review-specs","plan","route","implement","validate"]` (read from per-phase macro sub-events), or `null` when all sub-steps are done.
- [ ] An entity at `P_UNKNOWN` resolves `next_phase` to the first phase of its type's enum.
- [ ] An entity at the terminal phase returns `status: terminal`, `next_phase: null`, exit 0.
- [ ] An unbound `(entity_type, next_phase)` returns `status: unresolved` and exit 3 — no fabricated driver.
- [ ] `{slug}`/`{entity_type}` are validated (charset + ≤128 chars) before substitution; `{entity}` = `<entity_type>:<slug>`; tokens are substituted **positionally** into the argv list (never string-joined).
- [ ] The spec mandates the returned `command` be executed `shell=False` / never shell-interpolated, and states the same obligation applies to `probe_phase`.
- [ ] Reads are fresh every call (no persisted state); two calls with no intervening stamp return byte-identical results.
- [ ] **Fixture-target (charter contract):** `next_action` over a fixture entity (e.g. `transformation_pipeline:order_summary` at a known phase) using the `adev-migrations-eval` reference contract returns the contract's expected driver + kind.
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- The phase contract loads cleanly (phase-contract-core) and `get_phase` is available (lifecycle-log-and-phase-reads).
- `next_action` performs no writes. Phase-existence validation is **delegated to the contract loader** (single canonical source); `next_action` does not re-validate phase-name format.

## Behaviors

- **When** `next_action` is given an entity at phase `P` whose type's enum has a successor `P'`, and `SKILL_BY_PHASE` binds `(type, P')`, **then** it returns `{status:"ready", entity, current_phase:P, next_phase:P', driver, driver_kind, command}` (command positionally substituted) and exit 0.
- **When** the entity has no stamped phase (`P_UNKNOWN`), **then** `next_phase` is the first phase in the type's ordered enum.
- **When** the entity is at the terminal phase, **then** it returns `{status:"terminal", entity, current_phase, next_phase:null}` and exit 0.
- **When** `(entity_type, next_phase)` has no `SKILL_BY_PHASE` binding, **then** it returns `{status:"unresolved", entity, current_phase, next_phase}` and exit 3, naming the tuple — it never substitutes a fallback driver.
- **When** the `{slug}` part does not match `^[a-z0-9_\-]+$` or exceeds 128 chars, **then** it fails with `INVALID_ENTITY_ID:<id>` (id echoed bounded to 128 chars) and exit 2 before any substitution.
- **When** the entity's `entity_type` is absent from the contract, **then** it fails with `UNKNOWN_ENTITY_TYPE:<entity_type>` (the canonical code shared with `stamp`) and exit 2.
- **When** building the `ready` result, **then** every `{slug}`/`{entity_type}`/`{entity}` token in `command` is replaced positionally and no `{...}` placeholder remains; the result is documented as requiring `shell=False` execution.
- **When** the resolved driver's `kind` is `pipeline`, **then** the `ready` result additionally carries `macro_next` = the first step of `["specify","review-specs","plan","route","implement","validate"]` for which no `<next_phase>/<step>` macro sub-event exists, or `null` when all are present. `next_action` reads these sub-events fresh each call (so resume is correct after an interrupted macro); it does not itself dispatch the sub-step.
- **When** called twice with no intervening `stamp`, **then** both calls return byte-identical results (idempotent read).

## Postconditions

- The filesystem is unchanged (read-only).
- A `ready` result's `command` is a list of strings with all tokens resolved (no `{...}` remains) and is contractually executed `shell=False`.
- `status: unresolved` ⇒ exit 3 (distinct from 2=tool-error, 0=success) so callers can branch.

## Error Cases

| Condition | Expected Behavior | Error Code / Exit |
|-----------|-------------------|-------------------|
| `(entity_type, next_phase)` unbound | Return `status: unresolved`, hard-stop | exit 3 |
| `{slug}` not `^[a-z0-9_\-]+$` or >128 chars | Fail before substitution; bounded echo | `INVALID_ENTITY_ID` (exit 2) |
| Entity type absent from contract | Fail fast (canonical shared code) | `UNKNOWN_ENTITY_TYPE` (exit 2) |
| Contract fails to load | Delegate to loader's named error | (loader code, exit 2) |
| Log path escape | Reject before read | `PATH_ESCAPE` (exit 2) |
