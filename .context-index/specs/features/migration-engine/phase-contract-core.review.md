# Architecture Review: phase-contract-core

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/migration-engine/phase-contract-core.spec.md
> **Charter:** .context-index/specs/features/migration-engine/charter.md
> **Verdict:** PASS_WITH_NOTES (consolidated — see note)
> **last-reviewed-revision:** 3
> **file-sha:** 85c03c2666a1171ff30acfe2b40ca95229358c993e428197d0c81ad28cebd2b3
>
> **rev 3 (doc-only):** removed the stale "pipeline expansion deferred per charter" parenthetical now that the macro is v1 (expansion belongs to migrate-orchestrate; the loader still performs no expansion). No behavioral change.
>
> **Notes applied:** all legitimate findings folded into spec revision 2 (SKILL_BY_PHASE full-object shape; new behaviors for MISSING_COMMAND, INVALID_ENTITY_TYPE_NAME, CONTRACT_TOO_LARGE, CONTRACT_PARSE_ERROR, fixture-target, output-bounding; path-guard TOCTOU posture; safe YAML loader). SEC-1 runtime token-substitution deferred to the migrate-orchestrate spec by scope.

## Reviewers Dispatched

| ID | Name | Mode | Profile | Prompt |
|----|------|------|---------|--------|
| structural-architect | Structural Architect | subagent | reviewer-reasoning | plugin:review-specs/structural-architect-prompt.md |
| security-reviewer | Security Reviewer | subagent | reviewer-capable | plugin:review-specs/security-reviewer-prompt.md |
| consistency-analyzer | Consistency Analyzer | subagent | reviewer-fast | plugin:review-specs/consistency-analyzer-prompt.md |

## Structural Architect (structural-architect)

**Verdict:** PASS_WITH_NOTES

- **SA-1** (suggestion, contract shape / Behaviors): `pipeline` driver kind validates at load but its expansion is deferred to v2 (charter). Add a clause noting a `pipeline` kind validates yet has no resolution semantics in v1.
- **SA-2** (suggestion, Behavioral Contract / Postconditions): `SKILL_BY_PHASE` value notation differs — spec projects `driver`; charter says `{driver, driver_kind, command}`. State the projected value is the full normalized `driver` object (`{name, kind, command}`).
- **SA-3** (suggestion, Error Cases vs Behaviors): No rule for a `cli`-kind driver/probe that omits `command`. Add a `MISSING_COMMAND:<entity_type>:<phase>:<driver|probe>` validation rule.
- Boundary/dependency/constitution checks: clean (read-only, single-writer respected, no reach into sibling modules, fixture-target present).

## Security Reviewer (security-reviewer)

**Verdict:** PASS_WITH_NOTES (local-tool threat model: no network/auth surface)

- **SEC-1** (warning, input-validation): Token substitution (`{entity}`/`{slug}`/`{entity_type}`) into `command` argv is an injection surface **if tokens originate outside the contract**. Constrain token charset (`^[a-z0-9_\-]+$`) and require `shell=False`. *(Note: substitution happens at orchestrator dispatch, not in this loader — see consolidation.)*
- **SEC-2** (warning, data-exposure): Error codes + JSON summary echo contract field values verbatim; a mis-inlined credential could leak to logs/CI. Bound length/charset of echoed values; never echo `command` contents.
- **SEC-3** (warning, path-traversal): Path-safety guard has a TOCTOU window. Use `O_NOFOLLOW`/fd-pinned open or document the single-user accepted-risk.
- **SEC-4** (suggestion, rate-limiting): No size/depth limit on parsed YAML (billion-laughs). Use `yaml.safe_load` + a file-size guard.
- **SEC-5** (suggestion, secrets): Optional non-blocking validator warning if a `command` element matches a secret pattern.
- Authn/Authz: N/A (local CLI).

## Consistency Analyzer (consistency-analyzer)

**Verdict:** FAIL (as emitted) — see consolidation; on the merits these are warning-level.

- **CON-1** (no conflict): `driver.kind` notation matches the charter. Discarded.
- **CON-2** (warning→escalated, contract): `SKILL_BY_PHASE` value shape — same as SA-2. Clarify the projected value carries the full driver object (`{name, kind, command}`).
- **CON-3** (warning, naming): Spec uses `(entity_type, phase_name)`; charter uses `(entity_type, phase)`. Standardize to `phase`.
- **CON-4** (warning, contract): `CONTRACT_PARSE_ERROR` is in the Error Cases table but absent from Behaviors. Add the matching behavior.
- **CON-6** (warning→escalated, contract): Fixture-target check exists as Acceptance Criterion #7; analyzer wants it ALSO as an explicit Behavior. Reify as a Behavior for testability.
- **CON-5, CON-7** (no conflict): phase-name regex and driver-kind enum are valid refinements of the charter.

---

## Summary

**Total findings:** 11 (0 true blockers on the merits; consistency-analyzer escalated CON-2 & CON-6 to blocker — assessed warning-level; 6 warnings, 5 suggestions/no-conflict).

**Consolidation note:** The fast-tier consistency reviewer emitted BLOCK on CON-2 and CON-6. On assessment, both are warning-level: CON-2 is a notation/clarity reconciliation (the value IS the full driver object), and CON-6 is a strengthening (the charter mandate "at least one acceptance check" is already met by Acceptance Criterion #7). The lifecycle severity-stamping (degraded domain config) also recorded all findings at `warning`. Consolidated verdict: **PASS_WITH_NOTES**, contingent on folding the legitimate findings (SA-1/2/3, SEC-1..5, CON-2/3/4/6) into a spec revision.

**Action required:** Revise the spec to address the findings (a quick content revision), then proceed to `/adev:plan`. No full re-review required if treated as PASS_WITH_NOTES.
