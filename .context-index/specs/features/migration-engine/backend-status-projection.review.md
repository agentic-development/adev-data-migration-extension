# Architecture Review: backend-status-projection

> **Date:** 2026-06-03 · **Verdict:** PASS_WITH_NOTES
> **last-reviewed-revision:** 1
> **file-sha:** d1b2efbba8d6ee92dc807f862e74e3cde5ef2ff47707cd0653872c0e9829b0f6

Suite review. Reviewers: structural-architect (PASS_WITH_NOTES), security-reviewer (PASS_WITH_NOTES), consistency-analyzer (PASS_WITH_NOTES).

## Findings (all warning/suggestion)
- **SA-8** (warning): state explicitly that every `phase_blocked` reason (incl. `no-driver`, `dangling-upstream`) maps to `state: blocked` with the reason verbatim in `set_blocked_reason`; share the reason vocabulary (single source) with the frontier spec.
- **SA-9** (suggestion): note `sync_edges` projects topology only (drops `required_upstream_phase`) by design.
- **CON-7** (warning): specify how `done` vs `in-progress` is determined (via `probe_phase` reached, or last-stamped-phase position) — pick one and state it.
- **SEC-BSP-1** (warning): reason payload to `set_blocked_reason` = enumerated code only + bounded/validated implicated ids.
- **SEC-BSP-2** (warning): `BACKEND_PROJECTION_ERROR` must surface only the entity/edge key + sink error *code*, never the backend exception message (credential leak risk).
- **CON-4** (align): rename `BACKEND_UNAVAILABLE` ↔ `ENTITY_SOURCE_UNAVAILABLE` to a consistent `*_UNAVAILABLE` pattern (`STATUS_SINK_UNAVAILABLE`).

## Summary
PASS_WITH_NOTES — fold the notes into a content revision. No blockers. (Implementation remains gated on the task-backends module.)
