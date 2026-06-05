# Architecture Review: adev-native-adapter

> **Date:** 2026-06-05
> **Spec:** .context-index/specs/features/task-backends/adev-native-adapter.spec.md
> **Charter:** .context-index/specs/features/task-backends/charter.md
> **Verdict:** PASS_WITH_NOTES

> **last-reviewed-revision:** 2
> **file-sha:** <PENDING>

> Reviewer governance: `.context-index/governance/review.yaml` present; domain `software` resolved at
> `source_level: default`; `adev domain load-reviewers --module task-backends` returned 3 reviewers
> with **no DOMAIN_CONFIG_DEGRADED warning** (`warnings: []`). Severities are stamped from config
> (`severity_cap: blocker`, `blocker_threshold: 1`), not defaulted to `warning`.

## Reviewers Dispatched

| ID | Name | Mode | Profile | Prompt/Skill |
|----|------|------|---------|--------------|
| structural-architect | Structural Architect | subagent | reviewer-reasoning | plugin:review-specs/structural-architect-prompt.md |
| security-reviewer | Security Reviewer | subagent | reviewer-capable | plugin:review-specs/security-reviewer-prompt.md |
| consistency-analyzer | Consistency Analyzer | subagent | reviewer-fast | plugin:review-specs/consistency-analyzer-prompt.md |

## Structural Architect (structural-architect)

**Verdict:** PASS_WITH_NOTES

- **SA-1 — warning — Location: Behaviors / Error Cases.** The `STATUS_SINK_UNAVAILABLE` (cannot
  instantiate `getIssueManager`) vs `BACKEND_PROJECTION_ERROR` (runtime board call fails) boundary is now
  explicit and the 128-char suffix bound is stated — good. One residual gap: the spec does not say what
  happens when `upsert_status`/`set_blocked_reason` targets an entity-id that has no backing issue on the
  board (the implementation raises `INVALID_STATE` "unknown entity"). This behavior is unspecified.
  **Recommendation:** Add a Behavior/Error-Case row for "status op on an unregistered entity id".
- **SA-2 — suggestion — Location: Mapping.** The mapping packs phase/state/reason into issue
  fields/labels; consider stating the precedence when both a field and a label encode the same concept,
  to keep the round-trip deterministic.

## Security Reviewer (security-reviewer)

**Verdict:** PASS_WITH_NOTES

- **SEC-1 — warning — Category: data-exposure — Location: Behaviors (BACKEND_PROJECTION_ERROR).** The
  spec correctly mandates "sink error code only, no raw exception" and a 128-char suffix bound — the
  board-call failure path will not leak a stack trace. Confirmed sound. Residual: the spec does not state
  that the entity/edge identifier placed in the `BACKEND_PROJECTION_ERROR:<entity-or-edge>` suffix is
  itself already validated (`<entity_type>:<slug>`), so the suffix cannot carry attacker-controlled free
  text. It is true via the id-format gate, but the spec should make the suffix-content contract explicit.
  **Recommendation:** Note that the suffix carries only an already-validated id, never raw user/board text.
- **SEC-2 — suggestion — Category: input-validation.** Same `phase`-not-enumerated observation as the
  interface spec; lower severity here than for beads because the adev-native board writes phase as an
  issue field/label, not a CLI argv (no shell/flag-injection surface). Worth aligning for uniformity.

## Consistency Analyzer (consistency-analyzer)

**Verdict:** PASS

- No findings. Role coverage, the `phase:`/`phase-state:`/`blocked-reason:` token naming, the
  downstream→upstream edge direction, `INVALID_STATE` as the single canonical bad-state/reason code, and
  the fixture-target acceptance check all match the charter and the sibling beads-adapter spec. The
  adev-native mapping is the structural twin of the beads mapping at the role level, as the charter
  requires ("behave identically at the role level").

---

## Summary

**Total findings:** 4 (0 blockers, 2 warnings, 2 suggestions)
**Action required:** None blocking. Optionally specify the "status op on unregistered id" behavior (SA-1)
and the suffix-content contract (SEC-1) on the next revision. Spec remains ready for planning.

**Severity note (vs prior degraded run):** SA-1 and SEC-1 are `warning` from real config. No `blocker`
or `error` here — the adev-native adapter has no CLI-argv injection surface (it writes via the in-process
issue manager), so the `phase` gap stays advisory/warning rather than rising to `error` as it does for
the beads adapter. Verdict unchanged (PASS_WITH_NOTES).
