---
charter: migration-inventory
status: implemented
kind: behavioral
milestone: v1
created: 2026-06-23
updated: 2026-06-23
revision: 2
charter-revision: 2
source-manifest:
  sha: "076adeb"
  files:
    - extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py
  computed-at: "2026-06-23T16:42:49.989Z"
---

# Live Spec: Access-surface guard (centralization invariant enforcement)

A build-failing guard that makes "all dependency + metadata access flows through the central
inventory" a structurally enforced invariant rather than a convention. It forbids any code
outside the inventory module from reading `inventory.db` or raw `inventory.jsonl` directly —
mirroring the typed-node chokepoint's grep guard. Without it, a driver could quietly bypass the
store (open the SQLite file, parse the JSONL), creating a second access path and defeating the
single-source-of-truth design.

## Behavioral Contract

The guard scans the source tree for forbidden access patterns — opening/connecting to the
`inventory.db` path, or reading/parsing `inventory.jsonl` directly — and fails the build (test)
if any occur **outside an allowlisted set of inventory-module files**. The inventory store module
is the sole allowed access point. Violations are reported with file + line so they are
actionable. The guard runs as part of `pytest` (and CI), so a regression is caught before merge.

## System Constitution Reference

- **Principle 3 / Centralization (charter quality attribute).** Single access surface for
  deps + metadata, enforced structurally — not by reviewer vigilance.
- **Principle 6 — Fail visibly.** A bypass attempt fails the build loudly with the offending
  locations, never a silent second access path.
- **Patterns to Follow — single-writer / single source of truth.**

## Actionable Task Map

| Task | Description | Complexity |
|------|-------------|------------|
| Forbidden-pattern set | DB-path open/connect; raw `inventory.jsonl` read/parse | S |
| Allowlist | The inventory store module file(s) permitted to access the store | S |
| Guard test | Scan tree; fail with file+line on any out-of-module violation | M |
| CI wiring | Runs under `pytest`/CI so regressions block merge | S |
| Self-test fixtures | A deliberate violation fixture proves the guard fires | S |

## Visual Expectations

None — a build/test-time guard.

## Acceptance Criteria

- [ ] Code outside the inventory module that opens `inventory.db` fails the guard with file+line.
- [ ] Code outside the inventory module that reads/parses `inventory.jsonl` fails the guard.
- [ ] Access from within the allowlisted store module passes.
- [ ] A deliberate-violation fixture proves the guard fires (and is excluded from the real tree).
- [ ] The guard runs under `pytest` and blocks CI on violation.
- [ ] Quality gates pass; no constitutional violations.

## Preconditions

- The inventory store module path(s) are known and stable enough to allowlist; the allowlist is
  **enumerated explicitly** (the store module file(s) only) rather than pattern-inferred.
- The read CLI, the driver write surface, **and the existing bootstrap inventory writer**
  (`skills/migrate-bootstrap/bootstrap.py:write_inventory`) all route through the store API
  before the guard is enabled — otherwise the guard would flag legitimate pre-existing access.
  Migrating the bootstrap writer onto the store API is a precondition of enabling the guard.

## Behaviors

- **When** a file outside the inventory module opens/connects to the `inventory.db` path, **then**
  the guard test fails, naming the file and line.
- **When** a file outside the inventory module reads or parses `inventory.jsonl` directly, **then**
  the guard test fails, naming the file and line.
- **When** the only store access is within the allowlisted module, **then** the guard passes.
- **When** a new forbidden pattern is introduced (e.g. a new `sqlite3.connect` on the DB path
  outside the module), **then** the guard fails on the next run.
- **When** the guard runs in CI, **then** a violation blocks the merge.

## Postconditions

- The set of code paths that may touch the store directly equals the allowlist, build-enforced.
- Any regression that adds a bypass is caught before merge.

## Error Cases

| Condition | Expected behavior | Exit code |
|-----------|-------------------|-----------|
| Out-of-module DB access detected | guard test failure listing file+line | 2 |
| Out-of-module raw JSONL access detected | guard test failure listing file+line | 2 |
| Allowlist references a non-existent path | guard configuration error (fail visibly) | 2 |
| No violations | guard passes | 0 |
