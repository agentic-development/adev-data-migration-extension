# Architecture Review: backend-interfaces

> **Date:** 2026-06-05
> **Spec:** .context-index/specs/features/task-backends/backend-interfaces.spec.md
> **Charter:** .context-index/specs/features/task-backends/charter.md
> **Verdict:** PASS_WITH_NOTES

> **last-reviewed-revision:** 2
> **file-sha:** <PENDING>

> Reviewer governance: `.context-index/governance/review.yaml` present; domain `software` resolved at
> `source_level: default`; `adev domain load-reviewers --module task-backends` returned 3 reviewers
> with **no DOMAIN_CONFIG_DEGRADED warning** (`warnings: []`). Severities below are stamped from the
> domain/governance config (`severity_cap: blocker`, `blocker_threshold: 1`) — NOT defaulted to
> `warning` as in the prior degraded run.

## Reviewers Dispatched

| ID | Name | Mode | Profile | Prompt/Skill |
|----|------|------|---------|--------------|
| structural-architect | Structural Architect | subagent | reviewer-reasoning | plugin:review-specs/structural-architect-prompt.md |
| security-reviewer | Security Reviewer | subagent | reviewer-capable | plugin:review-specs/security-reviewer-prompt.md |
| consistency-analyzer | Consistency Analyzer | subagent | reviewer-fast | plugin:review-specs/consistency-analyzer-prompt.md |

## Structural Architect (structural-architect)

**Verdict:** PASS_WITH_NOTES

- **SA-1 — warning — Location: Behaviors / Role interfaces.** `upsert_status(entity_id, phase, state)`
  enumerates and validates `state` (`{done, blocked, in-progress}`) and `set_blocked_reason`'s `reason`,
  but the `phase` parameter has no declared domain (no enumerated `phase` set, no validation rule). The
  contract surface is asymmetric: two of three projection fields are closed sets, one is an open string.
  Adapters cannot uniformly validate `phase`.
  **Recommendation:** State whether `phase` is intentionally an open string (validated upstream by the
  phase-contract module) or should be bounded here; if open, say so in Behaviors so adapters do not each
  invent a rule.
- **SA-2 — suggestion — Location: Postconditions.** `list_entities()` unbounded-in-v1 is documented.
  Consider noting the expected upper bound (hundreds) in Acceptance Criteria so a conformance test can
  assert the design envelope rather than only prose.

## Security Reviewer (security-reviewer)

**Verdict:** PASS_WITH_NOTES

- **SEC-1 — warning — Category: input-validation — Location: Behaviors / Error Cases.** The id-format
  contract (`<entity_type>:<slug>`, bounded 128 chars, `INVALID_ENTITY_ID`) is well specified and closes
  the primary injection surface at the interface boundary. But the `phase` value carried by
  `upsert_status` is unconstrained at this contract level. Because a concrete adapter (beads) splices
  projection values into a CLI argv, an unvalidated `phase` is an injection surface this interface spec
  should bound (charset/length cap) rather than defer entirely to each adapter.
  **Recommendation:** Add an interface-level validation rule for `phase` (charset + length), mirroring
  the enumerated `state`/`reason` handling, so the constraint is inherited by every adapter. (OWASP A03
  — Injection; defense at the boundary.)
- **SEC-2 — suggestion — Category: secrets.** "Credentials by name only" is referenced; the fake adapter
  holds no secrets — noted for completeness, no action.

## Consistency Analyzer (consistency-analyzer)

**Verdict:** PASS

- No findings. Role signatures, `EntityRecord`/`DependencyEdge` shapes, the `<entity_type>:<slug>` key,
  and the `{from,to}` (downstream→upstream) edge convention match the charter Interface Contracts and the
  sibling adapter specs exactly. The single canonical `INVALID_STATE` (no `INVALID_REASON`) is consistent
  across all three specs; error-code and exit-code (2 for validation) conventions are uniform.

---

## Summary

**Total findings:** 4 (0 blockers, 2 warnings, 2 suggestions)
**Action required:** None blocking. Address SA-1 / SEC-1 (specify a `phase` validation rule at the
interface so adapters inherit it) on the next revision, or accept as a documented open string. Spec
remains ready for planning.

**Severity note (vs prior degraded run):** SEC-1 and SA-1 are now `warning` from real config (previously
the `warning` default was indistinguishable from "no governance"). No finding here rises to
`blocker`/`error`, so the consolidated verdict is unchanged (PASS_WITH_NOTES) — but see the beads-adapter
review, where the same `phase` gap is stamped `error` because that adapter constructs the CLI argv.
