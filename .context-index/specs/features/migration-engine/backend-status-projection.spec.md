# Live Spec: Backend Status Projection

<!-- Live Spec within the migration-engine charter.
     Parent Charter: .context-index/specs/features/migration-engine/charter.md -->

---
charter: migration-engine
kind: behavioral
status: validated
risk_level: medium
milestone: v1
revision: 2
charter-revision: 3
created: 2026-06-03
updated: 2026-06-03
depends-on: [task-backends interface]
source-manifest:
  sha: "0f3de65"
  files:
    - extensions/data-migration/engine/backend_projection.py
    - extensions/data-migration/engine/project_status.py
    - extensions/data-migration/engine/tests/test_backend_projection.py
    - extensions/data-migration/engine/tests/test_project_status_cli.py
    - extensions/data-migration/engine/tests/test_projection_fixture_target.py
  computed-at: "2026-06-03T22:38:51.766Z"
drift_detected: true
---

## Behavioral Contract

This spec defines how the engine **projects** each entity's phase status and the `depends_on`
dependency edges onto the chosen task backend through the **task-backends interface** — so an
external board (beads, adev-native, …) mirrors the lifecycle-log truth without the engine knowing
which backend it is. Projection is **one-way and idempotent**: the lifecycle log + contract are the
source of truth; the backend is a derived view. This is the engine's only write path to a backend;
it is the counterpart of the EntitySource read used by the frontier.

> **Module dependency.** This spec consumes the `task-backends` interface, which is defined and
> implemented in the separate `task-backends` module/charter. Implementation of this spec is **gated
> on that interface landing**; the interface shape below is the contract migration-engine requires.

### Consumed contract — StatusSink (provided by task-backends)

```
upsert_status(entity_id, phase, state)     # state ∈ {done, blocked, in-progress}
set_blocked_reason(entity_id, reason)      # reason = enumerated phase_blocked CODE only
sync_edges(edges)                          # edges = [{from, to}] depends_on set (topology only)
```

## System Constitution Reference

- **Principle:** "Disk + backend are the only truth … single writer per derived state." — The lifecycle log is the source; the backend is a projection. This CLI is the **only** writer of backend status/edges (no out-of-band edits).
- **Principle:** "Backend- and tooling-agnostic by contract." — Writes go through StatusSink; the engine never names a concrete backend.
- **Principle:** "Fail visibly, never silently … blocked phases are recorded, never silently dropped."
- **Principle:** "Idempotency." — Re-projecting unchanged state is a no-op (no churn, no duplicate edges).

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| Status projector | Map each entity's current phase + blocked reason → `upsert_status` / `set_blocked_reason` | medium |
| Edge projector | Diff `depends_on` edges against the backend; `sync_edges` to converge | medium |
| Idempotency | No-op when projection matches current backend state | small |
| Tests | project/converge/idempotent/blocked cases against a fake StatusSink; **fixture-target** | medium |

## Visual Expectations

Not applicable — CLI/library capability, no UI.

## Acceptance Criteria

- [ ] For each entity, the projector calls `upsert_status(entity_id, current_phase, state)`: `state = "done"` iff `probe_phase(entity, current_phase)` reports reached, else `"in-progress"`; `"blocked"` when the entity is in `phase_blocked`.
- [ ] EVERY `phase_blocked` reason (`upstream-not-ready`, `dangling-upstream`, `no-driver`) maps to `state: "blocked"` with the **enumerated reason code** passed verbatim to `set_blocked_reason`; implicated entity ids in the payload are validated + bounded (≤128 chars). Clearing a blocker removes it on the next projection.
- [ ] `sync_edges` projects **topology only** (`{from, to}`); it intentionally drops `required_upstream_phase` (the gate stays engine-side).
- [ ] `depends_on` edges are converged via `sync_edges` so the backend edge set equals the derived graph (additions and removals).
- [ ] Projection is idempotent: a second run with no lifecycle change issues no status/edge mutations (verified against the fake sink's call log).
- [ ] The projector is the ONLY writer to the backend status/edges; it performs no other backend mutation.
- [ ] A StatusSink error is surfaced (named error + non-zero exit), never silently swallowed.
- [ ] **Fixture-target (charter contract):** projecting the `adev-migrations-eval` entity set (with `order_summary` blocked on staging) to a fake StatusSink yields the expected `upsert_status`/`set_blocked_reason`/`sync_edges` calls, and a re-run is a no-op.
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- The phase contract loads cleanly; `get_phase` and the frontier/blocked computation are available.
- A StatusSink implementation (task-backends adapter) or a fake is injected.
- The source of truth (lifecycle log) is never mutated by this CLI.

## Behaviors

- **When** the projector runs for an entity at phase `P` that is not blocked, **then** it calls `upsert_status(entity_id, P, "done"|"in-progress")` reflecting whether `P` is the entity's reached phase vs an in-flight one.
- **When** an entity is blocked (per `phase_blocked`), **then** the projector calls `upsert_status(entity_id, P, "blocked")` and `set_blocked_reason(entity_id, <reason>)`.
- **When** a previously-blocked entity is no longer blocked, **then** the next projection clears the blocked reason and updates the status.
- **When** the derived `depends_on` edge set differs from the backend's, **then** `sync_edges` is called to converge (add missing, remove stale).
- **When** projection runs with no change since the last run, **then** it issues zero `upsert_status`/`set_blocked_reason`/`sync_edges` mutations (idempotent no-op).
- **When** a StatusSink call fails, **then** the projector reports `BACKEND_PROJECTION_ERROR:<entity-or-edge>` (the entity/edge key + the sink's error *code/type* ONLY — never the backend's raw exception message, which may carry connection/credential detail) and exit 2, having mutated the lifecycle log not at all.

## Postconditions

- After a successful projection, the backend's status + edge set equals the lifecycle-log-derived truth.
- The lifecycle log and contract are unchanged (one-way projection).
- On failure, exactly one named error is emitted; the source of truth is intact.

## Error Cases

| Condition | Expected Behavior | Error Code |
|-----------|-------------------|------------|
| StatusSink call fails | Surface, do not swallow | `BACKEND_PROJECTION_ERROR` (exit 2) |
| StatusSink unavailable | Fail fast | `STATUS_SINK_UNAVAILABLE` (exit 2) |
| Contract / log path escape | Reject before read | `PATH_ESCAPE` (exit 2) |
| Attempt to mutate source-of-truth log | Forbidden by design — projection is read-of-log only | (n/a — guarded) |
