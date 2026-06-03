# Architecture Review: lifecycle-log-and-phase-reads

> **Date:** 2026-06-03 · **Verdict:** PASS_WITH_NOTES
> **last-reviewed-revision:** 3
> **file-sha:** fc2a2e97f617d4d9242051996f205c8fd8503a8d4c437b097cd3e60bb9181d90
>
> **Notes applied in rev 2:** slug-collision/trust-boundary doc; probe `shell=False` + default timeout; `evidence` size/printable bound; malformed-last-line escalation.
> **rev 3 (engine-wide convention conformance) re-reviewed PASS:** `not-probeable` → exit 3 (distinct from not-reached's exit 1); corrupt historical lines counted + listed in `skipped[]`. structural/security/consistency all PASS, no regressions.

Suite review (4 specs reviewed together). Reviewers: structural-architect (PASS_WITH_NOTES), security-reviewer (PASS_WITH_NOTES), consistency-analyzer (PASS_WITH_NOTES).

## Findings (all warning/suggestion)
- **SA-1/CON-10** (suggestion): filename keys on `<slug>` only, so two entity types sharing a slug co-mingle in one `.jsonl`; safe via exact-`entity` filter, but document this explicitly as the integrity boundary.
- **SA-2** (warning): a malformed *last* JSONL line skipped silently could return a stale phase to `get_phase` → drives dispatch. Escalate when the skipped line would have been the resolved last transition; surface the warning in stdout.
- **SEC-LL-1** (warning): `probe_phase` needs a mandated default + configurable timeout (`probe.timeout_seconds`); `PROBE_EXEC_ERROR` path already exists.
- **SEC-LL-2** (warning): bound `evidence` serialized size (≤4 KiB) + printable-only; no credential material.
- **SEC-LL-3** (note): state the local-filesystem trust boundary for the log.
- **CON-3** (note): note phase-existence validation is delegated to the contract loader.

## Summary
PASS_WITH_NOTES — fold the notes into a content revision (documentation + probe-timeout + evidence-bound). No blockers.
