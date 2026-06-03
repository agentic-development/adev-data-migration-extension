# Live Spec: adev-native Adapter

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
  sha: "5d1a067"
  files:
    - extensions/data-migration/engine/backends/__init__.py
    - extensions/data-migration/engine/backends/adev_board_bridge.mjs
    - extensions/data-migration/engine/backends/adev_native.py
    - extensions/data-migration/engine/backends/errors.py
    - extensions/data-migration/engine/backends/factory.py
    - extensions/data-migration/engine/backends/tests/scratch_board.py
    - extensions/data-migration/engine/backends/tests/test_adev_native.py
    - extensions/data-migration/engine/backends/tests/test_conformance_adev_native.py
    - extensions/data-migration/engine/backends/tests/test_factory.py
  computed-at: "2026-06-03T20:19:42.082Z"
drift_detected: true
---

## Behavioral Contract

This spec defines the **adev-native adapter** — an implementation of the three backend roles
(`EntitySource`, `StatusSink`, `EntityRegistrar`) over adev's own task board (`tasks.json` via
`getIssueManager`). It maps migration entities to issues/epics, phase status to issue fields/labels,
and `depends_on` edges to issue dependency links — so a consumer using adev's native backend gets the
full migration board with zero extra infrastructure. It MUST pass the adapter-conformance suite from
`backend-interfaces`.

### Mapping (normative)

| Backend concept | adev-native representation |
|---|---|
| EntityRecord | one issue (type `feature`/`epic`) whose title/key carries `<entity_type>:<slug>` |
| `phase_status` + `state` | issue fields/labels (`phase:<PHASE>`, `phase-state:<done\|blocked\|in-progress>`) |
| `blocked_reason` | a `blocked-reason:<code>` label / field |
| DependencyEdge `{from,to}` | an issue dependency link (`addDependency`) downstream→upstream |

## System Constitution Reference

- **Principle:** "Backend-agnostic by contract." — Implements only the role interfaces; the engine never sees `tasks.json`.
- **Principle:** "Disk + backend are the only truth." — Reads/writes the adev board atomically (`getIssueManager`); never invents state.
- **Principle:** "Idempotency." — Re-projection issues no duplicate issues, links, or label churn.

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| EntitySource over board | `list_entities` from issues (parse id + upstream links) | medium |
| StatusSink over board | `upsert_status`/`set_blocked_reason`/`sync_edges` via issue fields + links | medium |
| EntityRegistrar over board | `register_entities`/`create_edges` (idempotent issue + link creation) | medium |
| Conformance | Pass the shared adapter-conformance suite | small |
| Tests | conformance run + **fixture-target** against a scratch board | medium |

## Visual Expectations

Not applicable.

## Acceptance Criteria

- [ ] The adapter implements all three roles over `getIssueManager`/`tasks.json` per the mapping above.
- [ ] `register_entities` creates one issue per entity keyed by `<entity_type>:<slug>`; re-running creates no duplicates (idempotent, dedupe by the keyed id).
- [ ] `create_edges`/`sync_edges` create/converge issue dependency links downstream→upstream; re-sync removes stale links and adds missing ones; no duplicate links.
- [ ] `list_entities` reconstructs `EntityRecord`s (id, entity_type, upstreams) from the board.
- [ ] `upsert_status`/`set_blocked_reason` set the phase/state/reason fields idempotently.
- [ ] The adapter **passes the adapter-conformance suite** unchanged.
- [ ] **Fixture-target (charter contract):** against a scratch adev board, the adapter round-trips the `adev-migrations-eval` entity set + `stg_* → order_summary` edges (register → list → sync_edges → list), and a re-run is a no-op.
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- A consumer manifest with `tasks.backend` configured (json/file) so `getIssueManager` resolves.
- Tests run against a scratch/temp board, never a real project board.

## Behaviors

- **When** `register_entities(es)` runs, **then** for each entity an issue is upserted keyed by `<entity_type>:<slug>`; an existing keyed issue is updated in place (no duplicate).
- **When** `create_edges(edges)`/`sync_edges(edges)` run, **then** issue dependency links are created/converged downstream→upstream to equal `edges`; stale links removed, missing added, duplicates avoided.
- **When** `list_entities()` runs, **then** it returns one `EntityRecord` per migration issue, with `upstreams` reconstructed from the dependency links.
- **When** `upsert_status(id, phase, state)` runs, **then** the issue's `phase`/`phase-state` fields are set; an unchanged re-call mutates nothing.
- **When** `set_blocked_reason(id, reason)` runs with an enumerated code (`{upstream-not-ready, dangling-upstream, no-driver}`), **then** the `blocked-reason` field is set; a non-enumerated reason → `INVALID_STATE` exit 2 (single canonical code).
- **When** `getIssueManager` cannot be instantiated (missing manifest / unresolvable `tasks.backend`), **then** `STATUS_SINK_UNAVAILABLE` exit 2; **when** a runtime board call fails, **then** `BACKEND_PROJECTION_ERROR:<entity-or-edge>` (sink error code only, no raw exception; suffix truncated to 128 chars) exit 2.

## Postconditions

- The adev board mirrors the registered entities, their phase/state/reason, and the `depends_on` link set.
- Re-running any operation with unchanged inputs is a no-op (idempotent).
- On failure, exactly one named error; no partial board mutation beyond what already succeeded atomically.

## Error Cases

| Condition | Expected Behavior | Error Code |
|-----------|-------------------|------------|
| `tasks.backend` not configured | Fail fast | `STATUS_SINK_UNAVAILABLE` (exit 2) |
| Board adapter call fails | Surface code only | `BACKEND_PROJECTION_ERROR` (exit 2) |
| Non-enumerated state/reason | Fail fast | `INVALID_STATE` (exit 2) |
| Entity id malformed | Fail fast | `INVALID_ENTITY_ID` (exit 2) |
