# Architecture Review: driver-resolution

> **Date:** 2026-06-03 · **Verdict:** PASS_WITH_NOTES (rev 4)
> **last-reviewed-revision:** 4
> **file-sha:** a7ebcf0d8caa8e6aca02ce9f25bf01c8043a9bbbbd5fdae9aab0883a3c31454f

## History
- **rev 1:** BLOCK (SEC-DR-1) → **rev 2:** PASS (shell=False, tagged union) → **rev 3:** PASS_WITH_NOTES (pipeline macro: `macro_next`).
- **rev 4 (correction):** the macro chain's first step is the adev skill **`specify`** (`/adev:specify`), not the engagement-specific `spec-pipeline`. Fixed chain is `["specify","plan","route","implement"]`; sub-events `<phase>/specify` … `<phase>/implement`. Skill-name correction only — no change to the macro mechanism.

**PASS_WITH_NOTES.** Ready for `/adev:build`.
