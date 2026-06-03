# Architecture Review: migrate-orchestrate

> **Date:** 2026-06-03 · **Verdict:** PASS (rev 3)
> **last-reviewed-revision:** 3
> **file-sha:** 1c440f3ba9c29426ae24831bd757a16d241f657b294c93d9c5a9a278ba6a325a

## History
- **rev 2:** PASS_WITH_NOTES (suite review — sanitization AC, DRIVER_NOT_FOUND exit code).
- **rev 3 (pipeline macro pulled into v1), re-reviewed PASS:** defines the `pipeline` macro dispatch — advance `/spec-pipeline → /adev:plan → /adev:route → /adev:implement` one sub-step/turn (named by `macro_next`), stamp `<phase>/<step>` macro sub-events (record-by-re-read), stamp the phase only when `macro_next` is null AND probe holds; resumable; a failed sub-step blocks at that step. This is where per-entity spec authoring + TDD implementation run during a migration. structural + consistency both PASS; macro seam consistent with driver-resolution.

**PASS.** Ready for `/adev:build`.
