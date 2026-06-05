# Architecture Review: migrate-bootstrap

> **Date:** 2026-06-05
> **Spec:** .context-index/specs/features/migration-skills/migrate-bootstrap.spec.md
> **Charter:** .context-index/specs/features/migration-skills/charter.md
> **Verdict:** PASS_WITH_NOTES
> **last-reviewed-revision:** 2
> **file-sha:** <PENDING>

Re-review under correctly-installed reviewer governance (`.context-index/governance/review.yaml`
present; `adev domain load-reviewers --module migration-skills` resolves 3 reviewers, software
domain, source `charter`, zero warnings). Reviewer-event severities now stamp from the real
reviewer registry (`severity_cap: blocker`) instead of the `DOMAIN_CONFIG_DEGRADED` warning default.

## Reviewers Dispatched

| ID | Name | Mode | Profile | Prompt |
|----|------|------|---------|--------|
| structural-architect | Structural Architect | subagent | reviewer-reasoning | plugin:review-specs/structural-architect-prompt.md |
| security-reviewer | Security Reviewer | subagent | reviewer-capable | plugin:review-specs/security-reviewer-prompt.md |
| consistency-analyzer | Consistency Analyzer | subagent | reviewer-fast | plugin:review-specs/consistency-analyzer-prompt.md |

## Structural Architect (structural-architect)

**Verdict:** PASS_WITH_NOTES

- **SA-1** — severity: `warning` — Location: Invocation Modes (line 50) / Behaviors / Error Cases.
  The `--refresh-graph` invocation mode is declared in the interface surface but has no
  corresponding entry in Behaviors, Acceptance Criteria, or Error Cases — its behavior, idempotency,
  and failure mode are unspecified. **Recommendation:** add a `When --refresh-graph …` behavior plus
  an acceptance row, or remove the mode from the interface until specified.

Otherwise structurally sound: clear behavioral contract, driver-delegation boundary respected
(dispatches enumerate/lineage drivers + `EntityRegistrar`, never implements them), every error
condition carries a named code, postconditions complete.

## Security Reviewer (security-reviewer)

**Verdict:** PASS

No findings. Path safety is covered (`PATH_ESCAPE` on a driver-dispatch path escaping project root,
Error Cases). Credentials-by-name is asserted for driver dispatch (System Constitution Reference).
Untrusted output is handled: the postcondition (line 109) marks entity-derived summary strings
(`dropped_tail[]`, `lineage_failed[]`, `dangling_upstreams[]`) as bounded/printable and
non-evaluable by downstream consumers. No injection, secrets, or data-exposure gap at the design
level for an internal scaffolder.

## Consistency Analyzer (consistency-analyzer)

**Verdict:** PASS_WITH_NOTES

- **CON-1** — severity: `warning` — category: domain-model/integrity — This Spec: frontmatter
  `status: validated`, `revision: 2`. Conflicts With: its own `source-manifest` block —
  `drift_detected: true` (confirmed via `lib/spec-drift.mjs::hasDrift` = true). The on-disk
  `migrate-bootstrap` SKILL/implementation has diverged from the reviewed revision, so a
  `validated` status overstates fidelity. **Recommendation:** re-run `/adev:validate` (or re-sync
  the source manifest) to clear drift, or demote status until reconciled.

Naming, error codes, and the bootstrap→orchestrate handoff are otherwise consistent with the
charter and constitution.

---

## Summary

**Total findings:** 2 (0 blockers, 2 warnings, 0 suggestions)
**Action required:** None blocking. Spec may proceed to planning. Address SA-1 (`--refresh-graph`
under-specification) and CON-1 (clear source-manifest drift) before the next implementation pass.

> Governance: gates.yaml `spec-to-plan` transition — no `approver_role` configured (informational).
