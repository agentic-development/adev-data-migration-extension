# Architecture Review: driver-resolution

> **Date:** 2026-06-03 · **Verdict:** BLOCK
> **last-reviewed-revision:** 1
> **file-sha:** f624e51f8a872e3bd71bfab88b5fdda7d1d13c92993da542d4dcb6cf724c3947

Suite review. Reviewers: structural-architect (PASS_WITH_NOTES), security-reviewer (**BLOCK**), consistency-analyzer (PASS_WITH_NOTES).

## Blockers
- **SEC-DR-1** (`security-reviewer:subprocess:a3f2c8b1`, anchor `#behaviors`): The substitution-safety claim is unenforceable without a normative end-to-end requirement. Add: the returned `command` list MUST be executed with `shell=False` (no string-join); propagate the same requirement to `probe_phase` (lifecycle-log). **This is the consolidated blocker.**

## Warnings / suggestions
- **SA-3 / CON-1 / CON-11**: define `next_action`'s result as an explicit tagged union (`status: ready|terminal|unresolved`) with `entity` in every variant; document `driver`=name, `driver_kind`=kind aliasing; state UNRESOLVED→`no-driver` is read from `driver_kind`.
- **SEC-DR-2**: clarify which token each regex screens (`{slug}` vs full `{entity}` `type:slug` with colon).
- **SEC-DR-3**: length-bound entity ids (≤128) at `INVALID_ENTITY_ID`/`UNKNOWN_ENTITY_TYPE`.
- **SA-4 / CON-3**: cite the single canonical source for `UNKNOWN_ENTITY_TYPE`.

## Summary
BLOCK on SEC-DR-1 (normative `shell=False`). Resolve via `/adev:specify --revise`, then re-review.
