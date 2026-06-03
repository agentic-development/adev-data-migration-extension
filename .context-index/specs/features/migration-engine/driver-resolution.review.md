# Architecture Review: driver-resolution

> **Date:** 2026-06-03 · **Verdict:** PASS_WITH_NOTES (rev 3)
> **last-reviewed-revision:** 3
> **file-sha:** cb26c3bc6afdcf093565626dc099f730f06341c38a180ce4d6f6d00b4f3ad59f

## History
- **rev 1:** BLOCK (SEC-DR-1 shell=False) → **rev 2:** PASS (folded normative shell=False, tagged union, token validation).
- **rev 3 (pipeline macro pulled into v1), re-reviewed:** `next_action` now returns `macro_next` (next un-done step in `[spec-pipeline,plan,route,implement]`) for a `pipeline` phase, read from per-phase macro sub-events. structural PASS_WITH_NOTES, consistency PASS — macro_next seam coherent with migrate-orchestrate; delegation purity preserved.

**PASS_WITH_NOTES.** Ready for `/adev:build`.
