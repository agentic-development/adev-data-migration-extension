# Live Spec: install-engine.sh Bootstrap + Install Docs

<!-- Live Spec within the extension-packaging charter.
     Parent Charter: .context-index/specs/features/extension-packaging/charter.md -->

---
charter: extension-packaging
kind: action
status: implemented
risk_level: medium
milestone: v1
revision: 2
charter-revision: 2
created: 2026-06-03
updated: 2026-06-03
source-manifest:
  sha: "e746d3c"
  files:
    - extensions/data-migration/README.md
    - extensions/data-migration/bin/install-engine.sh
    - extensions/data-migration/tests/test_install_engine.py
  computed-at: "2026-06-04T00:26:36.495Z"
---

## Behavioral Contract

This spec defines **`extensions/data-migration/bin/install-engine.sh`** — the out-of-band bootstrap
that delivers what `adev extension install` cannot: it copies the state-machine **engine** (the
`migration-engine` + `task-backends` code) and the `contracts/migration-phases.yaml` **template**
into a consumer's `.context-index/scripts/`, so the installed skills have a runnable engine. It is
**idempotent** and **path-safe**, and it is the second half of the documented two-step install
contract. This spec also covers the **install / bootstrap / extension-points documentation**.

## System Constitution Reference

- **Principle:** "Honor the install-channel constraint." — the engine is delivered here, never through `provides.*`.
- **Principle:** "Idempotency." — re-running the bootstrap is safe (no duplication, no clobber of consumer edits outside the engine dir).
- **Principle:** "Path safety." — the bootstrap rejects path escapes; targets are project-root-contained.
- **Principle:** "Credentials by name only" in any documented driver-config example.

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| `bin/install-engine.sh` | `shell=False`-safe (`set -euo pipefail`) idempotent copy of engine + contract template into `<consumer>/.context-index/scripts/` | medium |
| Path-safety guard | Resolve + assert the target is within the consumer project root; reject `..`/symlink escape | small |
| Idempotency | Re-run overwrites only engine-owned files; never touches consumer files outside the engine dir | small |
| Install docs | Two-step install (`adev extension install` + bootstrap) + extension-points guide (drivers the consumer supplies) | medium |
| Worked example | Install + bootstrap + run against `adev-migrations-eval` | small |
| Tests | bootstrap into a temp consumer; idempotent re-run; path-escape rejection; **fixture-target** | medium |

## Acceptance Criteria

- [ ] `bin/install-engine.sh` copies the engine (`migration-engine` + `task-backends` code) and `contracts/migration-phases.yaml` into `<consumer>/.context-index/scripts/`, producing a runnable engine (the consumer's skills can invoke the CLIs).
- [ ] The script begins `#!/usr/bin/env bash` with `set -euo pipefail`; it accepts the consumer root as an argument and **rejects** a target containing `..`, an absolute path outside the resolved consumer root, or a symlink escape (`PATH_ESCAPE`, non-zero exit).
- [ ] Re-running the bootstrap is idempotent: engine-owned files are refreshed; files outside the engine dir are never touched; no duplication.
- [ ] The install docs describe the **two-step** contract (`adev extension install` then `bin/install-engine.sh`) and the **extension points** a consumer must supply (source-enumeration, lineage, artifact-generation, CI, probe drivers named in `SKILL_BY_PHASE`).
- [ ] **Fixture-target (charter contract):** running `bin/install-engine.sh` against the `adev-migrations-eval` fixture (after `adev extension install`) yields a runnable engine in the fixture's `.context-index/scripts/`; a re-run is a no-op diff.
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- The engine modules (`migration-engine`, `task-backends`) are built and present in the extension source tree.
- The consumer has already run `adev extension install` (skills + domain + governance present).

## Behaviors

- **When** `bin/install-engine.sh <consumer-root>` runs, **then** it resolves and path-validates the target, then copies the engine + contract template into `<consumer-root>/.context-index/scripts/`.
- **When** the target path contains `..` / escapes the consumer root / traverses an escaping symlink, **then** it fails with `PATH_ESCAPE` and a non-zero exit before any copy.
- **When** re-run on an already-bootstrapped consumer, **then** it refreshes only engine-owned files (idempotent; no consumer-file clobber, no duplication).
- **When** the docs are followed by a new project, **then** install + bootstrap + supplying the documented drivers is sufficient to run a migration (no other knowledge required).

## Postconditions

- The consumer's `.context-index/scripts/` holds a runnable engine + the phase-contract template; the two-step install contract is satisfied.
- Re-running the bootstrap leaves a no-op diff for engine files and never alters consumer-owned files.

## Error Cases

| Condition | Expected Behavior | Error Code |
|-----------|-------------------|------------|
| Target path escapes consumer root | Reject before copy | `PATH_ESCAPE` (non-zero) |
| Engine source missing in extension tree | Fail fast | `ENGINE_SOURCE_MISSING` (non-zero) |
| Consumer `.context-index/` absent | Fail fast (run `adev:init` / install first) | `NO_CONTEXT_INDEX` (non-zero) |
| Missing/empty consumer-root argument | Reject before path resolution | `MISSING_ARG` (non-zero) |
