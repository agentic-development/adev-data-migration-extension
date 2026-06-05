# Architecture Review: extension-manifest

> **Date:** 2026-06-05
> **Spec:** .context-index/specs/features/extension-packaging/extension-manifest.spec.md
> **Charter:** .context-index/specs/features/extension-packaging/charter.md
> **Verdict:** PASS_WITH_NOTES
> **last-reviewed-revision:** 2
> **file-sha:** 4c144ce2f87197a9873442bc81620b4143d1bfeeceb359e5834f2845155a5d93

Reviewer registry resolved from `.context-index/governance/review.yaml` (software domain,
`adev domain load-reviewers --module extension-packaging`): 3 reviewers, **no DOMAIN_CONFIG_DEGRADED
warning**. `blocker_threshold: 1`; every reviewer `severity_cap: blocker` (no severity clamping —
findings carry their true severity, unlike the prior degraded run where severities defaulted to
`warning`).

## Reviewers Dispatched

| ID | Name | Mode | Profile | Prompt/Skill |
|----|------|------|---------|--------------|
| structural-architect | Structural Architect | subagent | reviewer-reasoning | plugin:review-specs/structural-architect-prompt.md |
| security-reviewer | Security Reviewer | subagent | reviewer-capable | plugin:review-specs/security-reviewer-prompt.md |
| consistency-analyzer | Consistency Analyzer | subagent | reviewer-fast | plugin:review-specs/consistency-analyzer-prompt.md |

## Structural Architect (structural-architect)

**Verdict:** PASS_WITH_NOTES

- **SA-1** — *severity:* warning — *Location:* Acceptance Criteria / Behaviors.
  The spec asserts `adev extension install` merges skills + domain + governance + samples "without
  error **or warning**", but `provides.governance` carries entries (`migration-contract-reviewer`,
  `cross-spec-seam-reviewer`, `migration-parity`) merged by `id` into a consumer that may already own
  those ids. The spec does not state the expected merge-collision behavior (project-wins vs. append vs.
  warn), so the "no warning" guarantee is under-specified against the ADR-0003 merge semantics the
  artifact references. *Recommendation:* add an explicit behavior/acceptance row for the
  governance-id-collision case (expected: project values win, new ids appended, no error).

- **SA-2** — *severity:* suggestion — *Location:* Domain Model (charter) / Behaviors.
  The manifest delivers `provides.domain-profile` with `extends: data-engineering`, but the spec does
  not state what happens if the consumer lacks the `data-engineering` base domain. *Recommendation:*
  note the expected behavior (install proceeds; the extended base is resolved by adev / documented as a
  precondition).

## Security Reviewer (security-reviewer)

**Verdict:** PASS_WITH_NOTES

- **SEC-1** — *severity:* warning — *Category:* input-validation — *Location:* Acceptance Criteria /
  Error Cases.
  AC explicitly requires `provides.governance` entries be **read-only reviewers / quality-gates (no
  side-effecting shell/network)**, and the artifact honors this (argv `command: ["pytest","-q"]`,
  `profile: read-only`). However the spec states this as a documentation requirement, not as an
  enforced/tested invariant: there is no acceptance row asserting the manifest is **rejected** if a
  governance `command` is supplied as a shell string (the artifact comment references
  `QUALITY_GATE_COMMAND_SHELL` but the spec does not). *Recommendation:* add an Error-Cases row:
  governance `command` as a shell string → install rejects (`QUALITY_GATE_COMMAND_SHELL`), so the
  read-only guarantee is test-enforced, not just documented.

- **SEC-2** — *severity:* suggestion — *Category:* secrets — *Location:* Acceptance Criteria.
  Constitution Principle 4 (credentials by name only) applies to any reviewer `prompt` text shipped in
  `provides.governance`. The wired prompts reference credentials by env-var name only (compliant), but
  the spec does not assert "no inlined secrets in any shipped governance prompt". *Recommendation:* add
  a one-line acceptance assertion to keep the guarantee under test.

## Consistency Analyzer (consistency-analyzer)

**Verdict:** PASS

No findings. Naming is consistent with the charter and the sibling spec
(`provides.{skills,domain-profile,governance,samples}`, kebab-case `data-migration`,
`bin/install-engine.sh` referenced identically in both specs). The engine-exclusion invariant is stated
identically here and in `install-engine-bootstrap.spec.md` (the two halves of the install-channel
contract agree). Domain-model entities (ExtensionManifest / EngineBootstrap / InstallContract) match the
charter.

---

## Summary

**Total findings:** 4 (0 blockers, 2 warnings, 2 suggestions)
**Action required:** None blocking. Spec is `status: validated`; the two warnings (SA-1 governance
merge-collision behavior, SEC-1 shell-command rejection as a tested invariant) are hardening notes that
may be folded into a future revision but do not block planning.

> Governance: `spec-to-plan` transition approver_role (if any) is informational; see
> `.context-index/governance/gates.yaml`.
