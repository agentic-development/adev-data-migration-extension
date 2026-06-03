# Architecture Review: dependency-graph-and-frontier

> **Date:** 2026-06-03 · **Verdict:** BLOCK
> **last-reviewed-revision:** 1
> **file-sha:** a6217bd866a9a4ef68a48e642a653336dfdaab115ec7419b17d6e3b19e8dd013

Suite review. Reviewers: structural-architect (**BLOCK**), security-reviewer (PASS_WITH_NOTES), consistency-analyzer (**BLOCK**).

## Blockers
- **SA-5 / CON-6** (`structural-architect:interface-mismatch:7c1a9e44`, anchor `#consumed-contract--entitysource-provided-by-task-backends`): AC promises `required_upstream_phase` "overridable per edge," but neither the `migration-phases@1` contract (`dependencies.default_required_upstream_phase` is global) nor the EntitySource `upstreams: ["<id>"]` shape can carry a per-edge value. **Resolve:** drop "overridable per edge" for v1 (global default only) — simplest, matches contract + interface.
- **CON-4** (`consistency-analyzer:error-code-collision:a1b2c3d4`, anchor `#error-cases`): `ENTITY_SOURCE_UNAVAILABLE` vs `backend-status-projection`'s `BACKEND_UNAVAILABLE` are asymmetric. **Resolve:** align to `ENTITY_SOURCE_UNAVAILABLE` / `STATUS_SINK_UNAVAILABLE`.

## Warnings / suggestions
- **SA-6**: remove `terminal` from the `phase_blocked` reason enum (it's a separate partition class; terminal entities are excluded, not blocked); specify reason precedence when multiple apply.
- **SA-7 / CON-5 / CON-11**: state that the frontier catches `next_action`'s per-entity exit-3 UNRESOLVED as `no-driver` (does not propagate the exit code); terminal detection reads `terminal:true`, not `next_phase==null`.
- **CON-2**: state edges are materialized as `{from: downstream, to: upstream}` to match `sync_edges`.
- **SEC-DG-1**: max-entity-count guard (`ENTITY_SET_TOO_LARGE`).
- **SEC-DG-2/3**: validate/bound upstream ids and the `DEPENDENCY_CYCLE:<entities>` member list in output.

## Summary
BLOCK on SA-5/CON-6 (per-edge override) + CON-4 (error-code naming). Resolve via `/adev:specify --revise`, then re-review.
