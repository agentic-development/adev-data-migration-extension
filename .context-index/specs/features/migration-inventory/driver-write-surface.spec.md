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
  sha: "fb50162"
  files:
    - extensions/data-migration/engine/bin/inventory_write.py
    - extensions/data-migration/engine/inventory/__init__.py
    - extensions/data-migration/engine/inventory/errors.py
    - extensions/data-migration/engine/inventory/write_cli.py
    - extensions/data-migration/engine/tests/test_inventory_write_atomicity.py
    - extensions/data-migration/engine/tests/test_inventory_write_bounds.py
    - extensions/data-migration/engine/tests/test_inventory_write_cli.py
    - extensions/data-migration/engine/tests/test_inventory_write_cycle.py
    - extensions/data-migration/engine/tests/test_inventory_write_fixture_target.py
  computed-at: "2026-06-23T16:23:59.755Z"
---

# Live Spec: Controlled driver write surface (set-metadata / add-dep / remove-dep)

The sanctioned, single-writer path for drivers (and the engine) to mutate inventory metadata and
dependency topology during orchestration. Without it, a driver that learns something (a probe
result, a generated artifact path, a refined dependency) would be forced to write out-of-band —
the exact thing the centralization invariant forbids. Every mutation goes through the inventory
store: applied to the DB, flushed to canonical JSONL atomically, idempotent on replay, and
cycle-safe.

## Behavioral Contract

Write verbs: `set-metadata <id> key=value`, `add-dep <from> <to>`, `remove-dep <from> <to>`.
Each validates the target exists, applies the change through the store (single-writer), and
re-flushes canonical JSONL via atomic temp+rename. `add-dep` rejects any edge that would create a
cycle (`DEPENDENCY_CYCLE`, nothing written). Re-adding an existing edge or removing a missing one
is an idempotent no-op (exit 0). `--dry-run` reports the intended change and writes nothing.

A `value` is parsed as a JSON literal when valid, else stored as a string — but the parse is
**bounded**: `json.loads` is called with `parse_constant` rejecting `Infinity`/`NaN`/`-Infinity`
(which are not valid JSON and would break byte-stable JSONL), plus a max value byte-length and
max nesting depth; a value exceeding the bounds fails with `INVALID_METADATA` (no silent partial
coercion). All writes go through the inventory store, inheriting its path-safety and atomic
single-writer guarantees (no separate path handling here). Because `metadata` is git-tracked and
opaque, `set-metadata` MUST reference credentials **by env-var name only** (Principle 4); the
surface SHOULD additionally fail with `METADATA_SECRET_SUSPECTED` on a high-confidence secret
pattern rather than silently committing a token. All verbs emit a structured JSON summary.

## System Constitution Reference

- **Principle 2 — Disk is truth; single writer.** All mutations route through the store; atomic
  temp+rename; canonical re-flush; no out-of-band edits.
- **Principle 6 — Fail visibly.** Cycle-creating edges and missing targets fail with named errors
  and write nothing — never a silent partial mutation.
- **Coding Standards.** `--dry-run`, JSON summary, named errors, uniform exit codes, path safety.

## Actionable Task Map

| Task | Description | Complexity |
|------|-------------|------------|
| Write verb scaffold | argv parsing, dispatch, JSON summary, exit-code map | S |
| `set-metadata` | Set `metadata[key]`; JSON-or-string value parse; flush | M |
| `add-dep` / `remove-dep` | Add/remove edge; idempotent; flush | M |
| Cycle guard | Reject edges that would create a cycle before write | M |
| Atomicity + single-writer | Apply via store; temp+rename; nothing partial on failure | M |
| Tests | Idempotency, cycle rejection, atomicity, dry-run, fixture-target | M |

## Visual Expectations

None.

## Acceptance Criteria

- [ ] `set-metadata <id> key=value` sets `metadata[key]` and re-flushes canonical JSONL atomically.
- [ ] `value` is stored as a JSON literal when valid JSON, else as a string.
- [ ] `add-dep <from> <to>` adds the edge; re-adding an existing edge is a no-op (exit 0).
- [ ] `remove-dep <from> <to>` removes the edge; removing a missing edge is a no-op (exit 0).
- [ ] `add-dep` that would create a cycle fails with `DEPENDENCY_CYCLE` and writes nothing.
- [ ] Any verb targeting a missing entity fails with `ENTITY_NOT_FOUND` and writes nothing.
- [ ] `--dry-run` reports the intended change and writes nothing.
- [ ] A crash mid-write leaves the prior committed JSONL intact (atomicity).
- [ ] Fixture-target acceptance checks; quality gates pass.

## Preconditions

- The inventory store is writable and the path is a repo-root descendant.
- The typed-node graph is available for the cycle check.

## Behaviors

- **When** `set-metadata <id> key=value` targets an existing entity, **then** `metadata[key]` is
  set and the change is flushed to canonical JSONL atomically.
- **When** the `value` is valid JSON, **then** it is stored as that JSON literal; **otherwise** it
  is stored as a string.
- **When** `add-dep <from> <to>` is invoked for an edge that does not exist and would not create a
  cycle, **then** the edge is added and flushed.
- **When** `add-dep` would create a cycle, **then** it fails with `DEPENDENCY_CYCLE` and writes
  nothing.
- **When** `add-dep`/`remove-dep` is invoked for an edge already in the target state, **then** it
  is an idempotent no-op (exit 0).
- **When** any write verb targets a non-existent entity, **then** it fails with `ENTITY_NOT_FOUND`
  and writes nothing.
- **When** `--dry-run` is supplied, **then** the verb reports the intended change and writes nothing.
- **When** a write fails partway, **then** the prior committed JSONL is intact (atomic temp+rename).

## Postconditions

- The store reflects the applied mutation; `inventory.jsonl` is re-flushed canonically.
- No mutation ever leaves a torn/partial file; rejected mutations change nothing.

## Error Cases

| Condition | Expected behavior | Exit code |
|-----------|-------------------|-----------|
| Target entity does not exist | `ENTITY_NOT_FOUND` naming the id; nothing written | 2 |
| `add-dep` would create a cycle | `DEPENDENCY_CYCLE` with bounded members; nothing written | 2 |
| Non-JSON-serializable / out-of-bounds metadata value | `INVALID_METADATA` naming the key; nothing written | 2 |
| High-confidence secret pattern in metadata value | `METADATA_SECRET_SUSPECTED`; nothing written | 2 |
| Malformed `key=value` (no `=`) | usage error naming the bad token | 2 |
| Store path escapes repo root | `PATH_ESCAPE`; nothing written | 2 |
| Re-add existing / remove missing edge | idempotent no-op | 0 |
