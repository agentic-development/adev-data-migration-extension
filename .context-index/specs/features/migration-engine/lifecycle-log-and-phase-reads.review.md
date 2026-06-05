# Architecture Review: lifecycle-log-and-phase-reads

> **Date:** 2026-06-05
> **Spec:** .context-index/specs/features/migration-engine/lifecycle-log-and-phase-reads.spec.md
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

- **SA-1** — severity: suggestion — Location: Log format / Behaviors (`stamp`) — `stamp` validates `to`/`from` against the contract but deliberately does NOT enforce phase adjacency (delegated to the orchestrator). The seam is correct; recommend a one-line forward-reference to driver-resolution/`next_action` so a reader knows where ordering IS enforced.

No blockers. The stamp/get_phase/probe_phase split (single writer, two read-only readers) is clean and matches the charter's single-writer invariant. Exit-code taxonomy (0 reached / 1 not-reached / 2 error / 3 not-probeable) is well-defined and the exit-3-vs-exit-1 distinction is correctly load-bearing.

## Security Reviewer (security-reviewer)

**Verdict:** PASS

- **SEC-1** — severity: suggestion — Category: input-validation — Location: `probe_phase` behavior — Probe executes a contract-supplied `command`. The spec correctly mandates `shell=False` (per driver-resolution SEC-DR-1) and a 30s wall-clock timeout, which closes shell-injection and unbounded-hang DoS at the design level. Hardening recommendation: state that `probe_phase` relies on driver-resolution having validated `{slug}`/`{entity_type}` charsets *before* the substituted argv reaches the child, so the trust boundary for substituted tokens is explicit at this call site too.
- **SEC-2** — severity: suggestion — Category: data-exposure — Location: `stamp` evidence bounding — `evidence` is already bounded to 4 KiB, printable-only, with `INVALID_EVIDENCE` rejecting credential-shaped values. Good. Recommend the printable/credential screen also apply to `blocker_reason` (a free-text field that is otherwise unbounded in the format).

No blockers. Path-safety guard screens all log paths before read/append; evidence is a bounded, non-credential sink by design.

## Consistency Analyzer (consistency-analyzer)

**Verdict:** PASS_WITH_NOTES

- **CON-1** — severity: warning — Category: contract — This Spec: "Two entity types sharing a slug intentionally share one `orders.jsonl`; the exact-`entity` filter is the **sole integrity boundary**." — Conflicts With: nothing contradictory, but this is a cross-spec integrity contract that `next_action` (driver-resolution.spec.md, `get_phase` consumer) and `backend-status-projection.spec.md` (reads per-entity phase) both silently rely on. Recommendation: the shared-file + exact-entity-filter contract should be named as an explicit invariant the sibling specs reference, not just stated here, so a future change to the log-file naming scheme cannot break the readers unnoticed. Documented single-user trust model makes this a warning, not a blocker.
- **CON-2** — severity: suggestion — Category: naming — `P_UNKNOWN` (here) vs the charter Domain Model's `current_phase` "derived from the last event"; the sentinel `P_UNKNOWN` is introduced here and reused by driver-resolution — confirm it is the single canonical sentinel (it is, in driver-resolution). No change needed; flagged only to lock the term.

---

## Summary

**Total findings:** 4 (0 blockers, 1 warning, 3 suggestions)
**Action required:** None blocking. CON-1 (shared-slug integrity boundary as an explicit cross-spec invariant) is a warning worth addressing before broad reuse but does not gate planning. Spec is ready for `/adev:plan`.

<!-- lifecycle tracking — OWNED by /adev:review-specs; downstream skills read state.steps.review, not these fields -->
last-reviewed-revision: 3
file-sha: 39d156b4586f318a981cc42fa3928bf55d5f9ec6b1b14c7ee10806b4ab6fd928
