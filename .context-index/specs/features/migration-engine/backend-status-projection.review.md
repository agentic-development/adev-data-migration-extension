# Architecture Review: backend-status-projection

> **Date:** 2026-06-05
> **Spec:** .context-index/specs/features/migration-engine/backend-status-projection.spec.md
> **Charter:** .context-index/specs/features/migration-engine/charter.md
> **Verdict:** PASS_WITH_NOTES

## Reviewers Dispatched

| ID | Name | Mode | Profile | Prompt/Skill |
|----|------|------|---------|--------------|
| structural-architect | Structural Architect | subagent | reviewer-reasoning | plugin:review-specs/structural-architect-prompt.md |
| security-reviewer | Security Reviewer | subagent | reviewer-capable | plugin:review-specs/security-reviewer-prompt.md |
| consistency-analyzer | Consistency Analyzer | subagent | reviewer-fast | plugin:review-specs/consistency-analyzer-prompt.md |

## Structural Architect (structural-architect)

**Verdict:** PASS

- **SA-1** — severity: suggestion — Location: "Module dependency" callout / `depends-on` — The spec correctly DECLARES its dependency on the `task-backends` interface and marks itself gated on that interface landing. Verified: the provider `task-backends/backend-interfaces.spec.md` exists and is `status: validated`, defining `StatusSink` with the exact `upsert_status`/`set_blocked_reason`/`sync_edges` signatures consumed here. The dependency is declared (not hidden) and resolvable — no blocker. Recommend the `depends-on` frontmatter reference the specific provider spec slug (`backend-interfaces`) rather than the prose "task-backends interface", so drift tooling can resolve it.

No blockers. One-way idempotent projection with the lifecycle log as source-of-truth and the backend as derived view is a clean dependency direction; this CLI being the SOLE writer of backend status/edges upholds the single-writer invariant.

## Security Reviewer (security-reviewer)

**Verdict:** PASS

- **SEC-1** — severity: suggestion — Category: data-exposure — Location: `BACKEND_PROJECTION_ERROR` behavior — Strong: the error surfaces the entity/edge key + the sink's error *code/type ONLY*, never the backend's raw exception message (which could carry connection strings/credentials). This is the right call (Principle 4, credentials-by-name). Recommend explicitly listing this as the redaction contract the task-backends adapters must honor on their side too, since the raw exception originates in the adapter.

No blockers. Implicated entity ids in `set_blocked_reason` payloads are validated + bounded to 128 chars; the projector never mutates the source-of-truth log (write isolation is a stated postcondition). Writes go through StatusSink only — no concrete backend named (Principle 3).

## Consistency Analyzer (consistency-analyzer)

**Verdict:** PASS_WITH_NOTES

- **CON-1** — severity: warning — Category: contract — This Spec: "EVERY `phase_blocked` reason maps to `state: blocked` with the enumerated reason code passed **verbatim** to `set_blocked_reason`." — Conflicts With: `task-backends/backend-interfaces.spec.md §Behaviors` (line ~108): `set_blocked_reason` rejects any non-enumerated reason with `INVALID_STATE` (exit 2). The two are compatible ONLY because the engine emits exactly the enumerated set `{upstream-not-ready, dangling-upstream, no-driver}`. This is a tight, undocumented coupling: if dependency-graph-and-frontier ever adds a fourth `phase_blocked` reason, this projector would pass it verbatim and the provider would hard-fail with `INVALID_STATE`. Recommendation: state the enumerated reason set as a SHARED constant owned by dependency-graph-and-frontier and referenced by both this spec and the task-backends interface, so the three specs cannot drift independently. Stamped warning (real integration-failure risk on future extension), not blocker (the current enumerations match exactly).
- **CON-2** — severity: suggestion — Category: contract — The `{from, to}` edge shape for `sync_edges` matches dependency-graph-and-frontier's materialized edges and the charter DependencyEdge; `sync_edges` correctly drops `required_upstream_phase` (gate stays engine-side). Consistent.

---

## Summary

**Total findings:** 4 (0 blockers, 1 warning, 3 suggestions)
**Action required:** None blocking. CON-1 (the blocked-reason enum is an implicit shared contract across three specs; a future fourth reason would cause an `INVALID_STATE` integration failure) is a tracked warning worth reconciling before the reason set is extended, but the current enumerations match and it does not gate planning. Spec is ready for `/adev:plan`.

<!-- lifecycle tracking — OWNED by /adev:review-specs; downstream skills read state.steps.review, not these fields -->
last-reviewed-revision: 2
file-sha: c262a0dbefe7b29133ddd6f9ecacd1d929affc27a4b3a5166d2f62299bd763a5
