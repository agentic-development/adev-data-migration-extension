# Architecture Review: beads-adapter

> **Date:** 2026-06-05
> **Spec:** .context-index/specs/features/task-backends/beads-adapter.spec.md
> **Charter:** .context-index/specs/features/task-backends/charter.md
> **Verdict:** PASS_WITH_NOTES

> **last-reviewed-revision:** 2
> **file-sha:** <PENDING>

> Reviewer governance: `.context-index/governance/review.yaml` present; domain `software` resolved at
> `source_level: default`; `adev domain load-reviewers --module task-backends` returned 3 reviewers
> with **no DOMAIN_CONFIG_DEGRADED warning** (`warnings: []`). Severities are stamped from config
> (`severity_cap: blocker`, `blocker_threshold: 1`), not defaulted to `warning`. This is the spec where
> the corrected stamping changes a finding's severity (`error`, previously a defaulted `warning`).

## Reviewers Dispatched

| ID | Name | Mode | Profile | Prompt/Skill |
|----|------|------|---------|--------------|
| structural-architect | Structural Architect | subagent | reviewer-reasoning | plugin:review-specs/structural-architect-prompt.md |
| security-reviewer | Security Reviewer | subagent | reviewer-capable | plugin:review-specs/security-reviewer-prompt.md |
| consistency-analyzer | Consistency Analyzer | subagent | reviewer-fast | plugin:review-specs/consistency-analyzer-prompt.md |

## Structural Architect (structural-architect)

**Verdict:** PASS_WITH_NOTES

- **SA-1 — warning — Location: Acceptance Criteria / Behaviors.** The spec requires "entity ids and label
  values validated against `<entity_type>:<slug>` / the enumerated label sets BEFORE insertion into the
  `br` argv array." But the `phase` value of `upsert_status` is written as a `phase:<phase>` label whose
  value is NOT one of the enumerated label sets (only `entity-type`, `phase-state`, `blocked-reason` are
  enumerated; `phase` is an open string). So the "validate all label values before argv" criterion has a
  hole the spec does not acknowledge.
  **Recommendation:** Either add `phase` to the enumerated/validated label values, or carve it out
  explicitly with its own charset+length rule, so the pre-argv-validation invariant is actually total.

## Security Reviewer (security-reviewer)

**Verdict:** PASS_WITH_NOTES

- **SEC-1 — error — Category: input-validation — Location: Acceptance Criteria ("validated BEFORE
  insertion into the `br` argv array") + Behaviors (upsert_status).** This is the corrected-severity
  finding. The spec's flag-injection defense is explicitly scoped to "entity ids and label values against
  the enumerated label sets." The `phase` value flows into the `["label","add",board_id,"phase:<phase>"]`
  argv (confirmed in `engine/backends/beads.py:308` — `want.add(f"{_PHASE_LABEL}{phase}")` — with no
  enumerated-set or charset check on `phase`; there is no `_VALID_PHASES` anywhere). Under `shell=False`
  a leading-`--` `phase` value cannot spawn a shell, but it CAN be parsed by `br` as an option flag to
  `br label add`, i.e. argv flag-injection — exactly the class the acceptance criterion claims to close.
  The spec's own stated invariant ("no unvalidated string reaches the invoker") is therefore not met for
  `phase`.
  **Recommendation:** Make `phase` validation an explicit acceptance criterion: validate `phase` against
  the phase-contract's enumerated phase set (or, minimally, a `^[A-Za-z][A-Za-z0-9_\-]*$` charset + length
  bound) BEFORE it enters the argv, identical to the id/label gate. (OWASP A03 — argument injection.)
  This is `error`, not `blocker`: the design intent and the gate mechanism already exist; the spec must
  extend the gate's scope to `phase`. It does not block planning, but must be fixed before the criterion
  can be claimed satisfied.
- **SEC-2 — warning — Category: data-exposure — Location: Behaviors / Error Cases.** Good: the spec
  mandates "br exit code only, no raw output that may carry tokens," and the implementation bounds the
  detail to 128 chars via `_bound_detail`. Residual: the spec does not state that the
  `BACKEND_PROJECTION_ERROR:<entity-or-edge>` suffix is an already-validated id (not raw `br` stdout).
  **Recommendation:** State the suffix carries only a validated id, never raw `br` output.

## Consistency Analyzer (consistency-analyzer)

**Verdict:** PASS

- No findings. The beads mapping (epic-as-entity, `phase:`/`phase-state:`/`blocked-reason:` labels,
  `br dep add <from> <to>` downstream→upstream) is the role-level twin of the adev-native adapter, as the
  charter requires. `STATUS_SINK_UNAVAILABLE` (missing `br`) / `BACKEND_PROJECTION_ERROR` (invocation
  fails) / `INVALID_STATE` (bad state-or-reason) / `INVALID_ENTITY_ID` naming matches the sibling specs
  and the interface spec exactly. "Credentials by name only" for beads remote/auth is consistent with the
  constitution Principle 4.

---

## Summary

**Total findings:** 3 (0 blockers, 1 error, 1 warning, 1 suggestion-tier — counted as: 0 blockers,
2 warnings-or-above [SEC-1 error, SA-1/SEC-2 warning])
**Action required:** None blocking planning, but SEC-1 (`error`) must be resolved before the
"all label values validated before argv" acceptance criterion can be honestly marked satisfied — extend
the pre-argv validation gate to cover `phase`. Spec is otherwise ready for planning.

**Severity note (vs prior degraded run):** SEC-1 — the unvalidated `phase` reaching the `br` argv — is
now stamped **`error`** (`severity_cap: blocker` permits it). In the prior DOMAIN_CONFIG_DEGRADED run this
SAME finding would have been emitted as a defaulted `warning`, masking that it contradicts the spec's own
flag-injection acceptance criterion. This is the concrete case the re-run was meant to surface: a real
`error` that the degraded run flattened to a generic note.
