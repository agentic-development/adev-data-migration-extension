# Architecture Review: driver-resolution

> **Date:** 2026-06-05
> **Spec:** .context-index/specs/features/migration-engine/driver-resolution.spec.md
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

- **SA-1** — severity: suggestion — Location: `macro_next` behavior — The fixed adev macro chain `["specify","review-specs","plan","route","implement","validate"]` is hard-coded into the result contract, with `route` conditionally skipped. This is a deliberate v1 simplification (resumable macro expansion). Recommend noting that the chain's membership is owned here and consumed by migrate-orchestrate, so a future chain change has a single edit site.

No blockers. The tagged-union result (`ready`/`terminal`/`unresolved`) with `status` discriminator and `entity` in every variant is a clean, total contract; consumers branch on `status`, never on `next_phase == null` (explicitly stated). Phase-existence validation is correctly delegated to the loader (single canonical source), avoiding duplicated validation logic.

## Security Reviewer (security-reviewer)

**Verdict:** PASS_WITH_NOTES

- **SEC-DR-1** — severity: warning — Category: input-validation — Location: "Token substitution + execution safety" / Postconditions — This spec is the owner of the substitution-safety contract and does the right things: `{slug}`/`{entity_type}` charset+length validation before substitution, positional argv substitution (never string-joined), and a mandate that the returned `command` be executed `shell=False`. The residual risk: `next_action` only *returns* the argv; it cannot *enforce* that the orchestrator (and `probe_phase`) execute it `shell=False` — the safety property depends on every caller honoring the contract. Recommendation: keep the explicit `shell=False` mandate in the result contract (done) AND add an acceptance check that the fixture-target/round-trip test asserts no consumer joins the argv into a string; treat any consumer that shell-interpolates as a constitution (Credentials-by-name / Principle 4) violation in its own review. This is the single most security-load-bearing seam in the engine, so it is stamped warning (not suggestion) to ensure caller-side enforcement is tracked.
- **SEC-1** — severity: suggestion — Category: data-exposure — Location: `INVALID_ENTITY_ID` behavior — The bad id is echoed bounded to 128 chars; confirm the same printable-strip applied elsewhere is applied here so a control-char-laden id cannot corrupt the terminal/log line.

No blockers. The charset guard + positional substitution + `shell=False` triad is a correct, defense-in-depth design against contract-supplied-argv injection.

## Consistency Analyzer (consistency-analyzer)

**Verdict:** PASS

No blocking findings.

- **CON-1** — severity: suggestion — Category: contract — The `{name, kind, command}` → `{driver, driver_kind, command}` rename is documented here and matches phase-contract-core's `SKILL_BY_PHASE` value object and the charter Interface Contract. `UNKNOWN_ENTITY_TYPE` is correctly reused as the canonical shared code with `stamp` (lifecycle-log-and-phase-reads). `unresolved` → exit 3 matches the charter's uniform exit-code space. Fully consistent; no change required.

---

## Summary

**Total findings:** 4 (0 blockers, 1 warning, 3 suggestions)
**Action required:** None blocking. SEC-DR-1 (caller-side `shell=False` enforcement must be asserted by consumer tests/reviews) is a tracked warning on the engine's most security-load-bearing seam but does not gate planning. Spec is ready for `/adev:plan`.

<!-- lifecycle tracking — OWNED by /adev:review-specs; downstream skills read state.steps.review, not these fields -->
last-reviewed-revision: 5
file-sha: 0cc7deae826da1c9b506639f515ba6e0cc5e6745ae4a463c61a29ba2c06d3e47
