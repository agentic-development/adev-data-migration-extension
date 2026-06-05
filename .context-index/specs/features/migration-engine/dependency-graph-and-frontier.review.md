# Architecture Review: dependency-graph-and-frontier

> **Date:** 2026-06-05
> **Spec:** .context-index/specs/features/migration-engine/dependency-graph-and-frontier.spec.md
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

- **SA-1** — severity: suggestion — Location: Postconditions (partition statement) — The disjoint-partition invariant (`phase_ready ∪ phase_blocked(next-phase) ∪ terminal`) is excellent and testable. Recommend the fixture-target test explicitly assert the partition is exhaustive (no entity silently absent), since that is the load-bearing correctness property.
- **SA-2** — severity: suggestion — Location: Readiness gate (v1) — The single global `default_required_upstream_phase` with no per-edge override is a clearly-bounded v1 decision with the deferral stated. Good. No change required.

No blockers. The EntitySource consumed contract (`list_entities()` → `{id, entity_type, upstreams}`) keeps the engine backend-agnostic (Principle 3); edges materialized as `{from, to}` match backend-status-projection's `sync_edges` and the charter DependencyEdge — the cross-spec edge shape is consistent.

## Security Reviewer (security-reviewer)

**Verdict:** PASS

- **SEC-1** — severity: suggestion — Category: data-exposure — Location: `dangling-upstream` / cycle reporting — Implicated ids are validated + bounded to 128 chars and cycle member lists capped at ≤10 `+N more`. This correctly bounds output-size DoS and control-char injection from a malicious registry. Recommendation: state the printable-strip (not just length-bound) is applied to ids surfaced from `EntitySource`, since those originate outside the engine's trust boundary.

No blockers. The entity-count cap (`ENTITY_SET_TOO_LARGE`, default 10,000) before graph construction closes the unbounded-graph DoS vector; cycle detection prevents infinite loops. EntitySource is consumed as an interface, never a concrete backend.

## Consistency Analyzer (consistency-analyzer)

**Verdict:** PASS

No blocking findings.

- **CON-1** — severity: suggestion — Category: contract — The `phase_blocked` reason set `{upstream-not-ready, dangling-upstream, no-driver}` and the precedence `dangling-upstream > no-driver > upstream-not-ready` are consistent with backend-status-projection.spec.md, which maps EVERY one of these reasons to `state: "blocked"` + verbatim `set_blocked_reason`. The `no-driver` reason correctly corresponds to driver-resolution's `unresolved`/exit-3 caught per-entity. Edge `{from, to}` shape matches the charter and the projection spec. Counted/listed fault sets (`dangling_upstreams[]`, `no_driver[]`, `upstream_not_ready[]`) match the charter "tolerated faults are counted and surfaced" invariant. Fully consistent.

---

## Summary

**Total findings:** 3 (0 blockers, 0 warnings, 3 suggestions)
**Action required:** None blocking. Spec passes and is ready for `/adev:plan`.

<!-- lifecycle tracking — OWNED by /adev:review-specs; downstream skills read state.steps.review, not these fields -->
last-reviewed-revision: 3
file-sha: a223876bb338d4f19028b2b03b9358a217187f764afc098aad33f36f617901c4
