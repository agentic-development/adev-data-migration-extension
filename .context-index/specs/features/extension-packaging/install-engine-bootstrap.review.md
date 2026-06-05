# Architecture Review: install-engine-bootstrap

> **Date:** 2026-06-05
> **Spec:** .context-index/specs/features/extension-packaging/install-engine-bootstrap.spec.md
> **Charter:** .context-index/specs/features/extension-packaging/charter.md
> **Verdict:** PASS_WITH_NOTES
> **last-reviewed-revision:** 2
> **file-sha:** a35d40e61fd2d36da8b0bd9a4557362865e85ef43992af86c11b8f78005775d7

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

**Verdict:** PASS

No structural findings. The bootstrap spec has a complete, traceable contract: the four error codes
(`MISSING_ARG`, `PATH_ESCAPE`, `ENGINE_SOURCE_MISSING`, `NO_CONTEXT_INDEX`) each have a precondition,
an expected behavior, and a non-zero exit; the data flow (resolve → path-validate → copy engine +
helper scripts + contract template into `<consumer>/.context-index/scripts/`) is single-directional and
matches the artifact. Module boundaries are respected: this spec delivers exactly what `provides.*`
cannot, and never reaches into the manifest's channel. Dependency direction is inward (consumes engine
source surfaces; produces a consumer-local runnable engine). Aligns with constitution Principle 2
(idempotency) and the Path-safety coding standard.

## Security Reviewer (security-reviewer)

**Verdict:** PASS_WITH_NOTES

- **SEC-1** — *severity:* warning — *Category:* path-traversal — *Location:* Behaviors / Error Cases.
  The spec correctly requires rejection of `..`, absolute escapes, and **symlink** escapes with
  `PATH_ESCAPE` before any copy, and the artifact implements lexical `..` screening plus
  realpath-containment. However the spec describes symlink-escape rejection only in prose; it does not
  pin the **resolution semantics** (the artifact canonicalizes the parent chain via `cd … && pwd -P`
  because BSD/macOS `realpath` lacks `-m`). On a consumer where the leaf or an intermediate path
  component is a symlink pointing outside the declared root, the guarantee depends on that specific
  resolution order. *Recommendation:* add an Error-Cases row (or a precondition) stating the symlink
  resolution is parent-chain canonicalization and that the copy target is pinned to the **resolved**
  root, so the rejection contract is unambiguous and portable. This is a hardening note, not a defect —
  the artifact already does the right thing.

- **SEC-2** — *severity:* suggestion — *Category:* secrets — *Location:* System Constitution Reference.
  The spec cites "Credentials by name only" for documented driver-config examples. The bootstrap script
  itself references no credentials (compliant). *Recommendation:* keep the install/extension-points docs
  under the same env-var-name-only check when the worked example is expanded.

## Consistency Analyzer (consistency-analyzer)

**Verdict:** PASS

No findings. The error-code namespace (`PATH_ESCAPE`, `ENGINE_SOURCE_MISSING`, `NO_CONTEXT_INDEX`,
`MISSING_ARG`) is disjoint from the sibling manifest spec's findings (no `ERROR_CODE_COLLISION`). The
`.context-index/scripts/` destination, the two-step install contract, and the engine-exclusion
invariant are described identically to `extension-manifest.spec.md` and the charter — producing and
consuming halves of the InstallContract agree on shape. Naming (`bin/install-engine.sh`, kebab-case
skill dirs, `contracts/migration-phases.yaml`) is consistent across specs, charter, and the artifact.

---

## Summary

**Total findings:** 3 (0 blockers, 1 warning, 2 suggestions)
**Action required:** None blocking. Spec is `status: validated`; SEC-1 (pin symlink-resolution
semantics in the error contract) is a portability/clarity hardening note that may be folded into a
future revision but does not block planning.

> Governance: `spec-to-plan` transition approver_role (if any) is informational; see
> `.context-index/governance/gates.yaml`.
