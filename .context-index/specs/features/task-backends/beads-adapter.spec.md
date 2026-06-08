# Live Spec: beads Adapter

<!-- Live Spec within the task-backends charter.
     Parent Charter: .context-index/specs/features/task-backends/charter.md -->

---
charter: task-backends
kind: behavioral
status: validated
risk_level: medium
milestone: v1
revision: 2
charter-revision: 2
created: 2026-06-03
updated: 2026-06-03
source-manifest:
  sha: "0ea37c9"
  files:
    - extensions/data-migration/engine/backends/__init__.py
    - extensions/data-migration/engine/backends/beads.py
    - extensions/data-migration/engine/backends/factory.py
    - extensions/data-migration/engine/backends/tests/fake_br.py
    - extensions/data-migration/engine/backends/tests/test_beads.py
    - extensions/data-migration/engine/backends/tests/test_beads_integration.py
    - extensions/data-migration/engine/backends/tests/test_conformance_beads.py
    - extensions/data-migration/engine/backends/tests/test_factory.py
  computed-at: "2026-06-08T16:20:32.820Z"
---

## Behavioral Contract

This spec defines the **beads adapter** — an implementation of the three backend roles over the beads
(`br`) CLI, for consumers whose task backend is beads. Entities map to beads epics, phase status to
labels, and `depends_on` edges to `br dep` relations. It MUST pass the adapter-conformance suite from
`backend-interfaces` and behave identically (at the role level) to the adev-native adapter. `br` is an
optional dependency — required only when this adapter is selected.

### Mapping (normative)

| Backend concept | beads representation |
|---|---|
| EntityRecord | one beads epic whose title carries `<entity_type>:<slug>`, label `entity-type:<entity_type>` |
| `phase_status` + `state` | labels `phase:<PHASE>`, `phase-state:<done\|blocked\|in-progress>` |
| `blocked_reason` | label `blocked-reason:<code>` |
| DependencyEdge `{from,to}` | `br dep add <from> <to>` (downstream depends on upstream) |

## System Constitution Reference

- **Principle:** "Backend-agnostic by contract." — Implements only the role interfaces; the engine never shells out to `br`.
- **Principle:** "Idempotency." — Epics deduped by title+label; `br dep` edges deduped; re-projection no-ops.
- **Principle:** "Credentials by name only." — Any beads remote/auth is referenced by env-var name; never inlined.
- **Principle:** "Fail visibly." — `br` failures surface as named errors per the exit-code convention.

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| `br` wrapper | Thin, injectable `br` invoker (`shell=False`, argv) for testability | small |
| EntitySource over beads | `list_entities` from epics + `br dep` graph | medium |
| StatusSink over beads | `upsert_status`/`set_blocked_reason`/`sync_edges` via labels + `br dep` | medium |
| EntityRegistrar over beads | `register_entities`/`create_edges` (idempotent epic + dep creation) | medium |
| Conformance | Pass the shared adapter-conformance suite | small |
| Tests | conformance against a fake `br` invoker; **fixture-target** | medium |

## Visual Expectations

Not applicable.

## Acceptance Criteria

- [ ] The adapter implements all three roles over `br` per the mapping above, invoking `br` with `shell=False` argv (no string-join).
- [ ] `register_entities` creates one epic per entity (title `<entity_type>:<slug>` + `entity-type:` label); re-running dedupes by title+label (no duplicate epics).
- [ ] `create_edges`/`sync_edges` manage `br dep` edges downstream→upstream; converge on `sync_edges` (add missing, remove stale); no duplicate deps.
- [ ] `list_entities` reconstructs `EntityRecord`s from epics + the `br dep` graph.
- [ ] `upsert_status`/`set_blocked_reason` set/replace the `phase:`/`phase-state:`/`blocked-reason:` labels idempotently.
- [ ] The adapter **passes the adapter-conformance suite** unchanged (same suite the fake + adev-native pass).
- [ ] `br` is invoked through an **injectable wrapper** so tests run against a fake invoker (no real `br` needed in CI); a missing `br` at runtime → `STATUS_SINK_UNAVAILABLE` (exit 2).
- [ ] Entity ids and label values are **validated BEFORE insertion into the `br` argv array** — no unvalidated string reaches the invoker (blocks flag-injection like a value beginning with `--`, even under `shell=False`). Entity ids are checked against `<entity_type>:<slug>`; `state`/`reason` against their enumerated sets; and `phase` (open/contract-defined, not a closed enum) against a **safe label-token form** (leading alphanumeric, then word-ish chars, bounded length) — a non-conforming `phase` fails fast with `INVALID_STATE` (exit 2). `BACKEND_PROJECTION_ERROR` suffix truncated to 128 chars.
- [ ] **Fixture-target (charter contract):** against a fake `br` invoker, the adapter round-trips the `adev-migrations-eval` entity set + `stg_* → order_summary` edges (register → list → sync_edges → list); a re-run is a no-op.
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- The beads adapter is selected via `BackendConfig{backend: "beads"}`.
- Tests inject a fake `br` invoker; real `br` is not required for the suite.
- Any beads auth/remote is referenced by env-var name.

## Behaviors

- **When** `register_entities(es)` runs, **then** one epic per entity is created (title `<entity_type>:<slug>`, `entity-type:` label); a matching existing epic is reused (dedupe by title+label).
- **When** `create_edges`/`sync_edges` run, **then** `br dep` edges are created/converged downstream→upstream to equal `edges`; stale removed, missing added, no duplicates.
- **When** `list_entities()` runs, **then** it returns one `EntityRecord` per epic with `upstreams` from the `br dep` graph.
- **When** `upsert_status(id, phase, state)` runs, **then** the `phase:`/`phase-state:` labels are set (old phase labels replaced); unchanged re-call mutates nothing.
- **When** `set_blocked_reason(id, reason)` runs with an enumerated code, **then** the `blocked-reason:` label is set; a non-enumerated reason → `INVALID_STATE` exit 2.
- **When** `br` is not on PATH (and the adapter is selected), **then** the adapter fails with `STATUS_SINK_UNAVAILABLE` exit 2 (never a silent skip).
- **When** a `br` invocation fails, **then** the adapter surfaces `BACKEND_PROJECTION_ERROR:<entity-or-edge>` (br exit code only, no raw output that may carry tokens) exit 2.

## Postconditions

- The beads board mirrors the registered entities, their phase/state/reason labels, and the `br dep` edge set.
- Re-running any operation with unchanged inputs is a no-op.
- On failure, exactly one named error; no partial mutation beyond atomic `br` calls already applied.

## Error Cases

| Condition | Expected Behavior | Error Code |
|-----------|-------------------|------------|
| `br` not on PATH (adapter selected) | Fail fast | `STATUS_SINK_UNAVAILABLE` (exit 2) |
| `br` invocation fails | Surface code only | `BACKEND_PROJECTION_ERROR` (exit 2) |
| Non-enumerated state/reason | Fail fast | `INVALID_STATE` (exit 2) |
| `phase` not a safe label token (empty, leading `-`, unsafe chars) | Fail fast (before argv) | `INVALID_STATE` (exit 2) |
| Entity id malformed | Fail fast | `INVALID_ENTITY_ID` (exit 2) |
