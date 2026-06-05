# Architecture Review: migrate-orchestrate

> **Date:** 2026-06-05
> **Spec:** .context-index/specs/features/migration-skills/migrate-orchestrate.spec.md
> **Charter:** .context-index/specs/features/migration-skills/charter.md
> **Verdict:** PASS_WITH_NOTES
> **last-reviewed-revision:** 5
> **file-sha:** <PENDING>

Re-review under correctly-installed reviewer governance. `adev domain load-reviewers --module
migration-skills` resolves 3 reviewers (software domain, source `charter`, zero warnings).
Reviewer-event severities now stamp from the real reviewer registry (`severity_cap: blocker`)
rather than the degraded `warning` default.

## History
- **rev 2:** PASS_WITH_NOTES → **rev 3:** PASS (pipeline macro dispatch) → **rev 4:** correction
  (`/adev:specify`, not `/spec-pipeline`).
- **rev 5:** macro is the full adev lifecycle `/adev:specify → /adev:review-specs → /adev:plan →
  /adev:route → /adev:implement → /adev:validate`, one sub-step/turn, resumable; `/adev:review-specs`
  and `/adev:validate` are gate sub-steps.
- **2026-06-05 (this review):** re-run for correctly-stamped severities under installed governance.

## Reviewers Dispatched

| ID | Name | Mode | Profile | Prompt |
|----|------|------|---------|--------|
| structural-architect | Structural Architect | subagent | reviewer-reasoning | plugin:review-specs/structural-architect-prompt.md |
| security-reviewer | Security Reviewer | subagent | reviewer-capable | plugin:review-specs/security-reviewer-prompt.md |
| consistency-analyzer | Consistency Analyzer | subagent | reviewer-fast | plugin:review-specs/consistency-analyzer-prompt.md |

## Structural Architect (structural-architect)

**Verdict:** PASS

No findings. The state-machine contract is sound: readiness-frontier read fresh each turn,
probe-before-dispatch, dispatch-by-`driver_kind`, macro-expansion of `pipeline` phases (one
sub-step/turn, `macro_next`-resumable), record-by-re-read, `DRIVER_NOT_FOUND` hard-stop with no
fabricated fallback, and explicit loop-termination (no infinite resume). Delegation purity holds —
no phase work is inlined in the orchestrator. Every error condition carries a named code/state.

## Security Reviewer (security-reviewer)

**Verdict:** PASS_WITH_NOTES

- **SEC-1** — severity: `warning` — category: input-validation — The spec correctly identifies the
  prompt-injection surface (entity-derived values — entity id, phase name, driver path — interpolated
  into a subagent dispatch prompt) and carries an acceptance criterion requiring those values be
  sanitized/escaped before interpolation (Acceptance Criteria, line 90), plus path validation and
  credentials-by-name (line 89). The control is specified but there is **no explicit negative-test
  acceptance** that drives a maliciously-named source entity through the fixture-target to prove the
  sanitization actually holds. **Recommendation:** add an acceptance row asserting a crafted/corrupt
  entity name (e.g. containing prompt-control sequences) is neutralized before dispatch — OWASP LLM01
  (prompt injection). This is design-complete; the gap is test coverage, not a missing control —
  hence `warning`, not `blocker`.

Credentials-by-name, no-AI-attribution, and pre-dispatch path validation (reject `..`/escapes,
`PATH_ESCAPE`) are all asserted. No data-exposure or secrets gap.

## Consistency Analyzer (consistency-analyzer)

**Verdict:** PASS_WITH_NOTES

- **CON-1** — severity: `warning` — category: domain-model/integrity — This Spec: frontmatter
  `status: validated`, `revision: 5`. Conflicts With: its own `source-manifest` block —
  `drift_detected: true` (confirmed via `lib/spec-drift.mjs::hasDrift` = true). The on-disk
  `migrate-orchestrate` implementation has diverged from reviewed rev 5; `validated` overstates
  fidelity. **Recommendation:** re-run `/adev:validate` / re-sync the source manifest to clear drift,
  or demote status until reconciled.

The macro sub-pipeline naming and the driver-kind vocabulary are otherwise consistent with the
charter Capability Map and the constitution's delegation principle.

---

## Summary

**Total findings:** 2 (0 blockers, 2 warnings, 0 suggestions)
**Action required:** None blocking. Spec may proceed to planning. Address SEC-1 (add a malicious-
entity-name negative test) and CON-1 (clear source-manifest drift) before the next implementation
pass.

> Governance: gates.yaml `spec-to-plan` transition — no `approver_role` configured (informational).
