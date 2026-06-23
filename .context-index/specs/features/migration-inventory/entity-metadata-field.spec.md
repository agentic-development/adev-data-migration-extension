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
  sha: "8d27e44"
  files:
    - .context-index/specs/features/task-backends/charter.md
    - extensions/data-migration/engine/backends/__init__.py
    - extensions/data-migration/engine/backends/adev_native.py
    - extensions/data-migration/engine/backends/beads.py
    - extensions/data-migration/engine/backends/conformance.py
    - extensions/data-migration/engine/backends/errors.py
    - extensions/data-migration/engine/backends/fake.py
    - extensions/data-migration/engine/backends/tests/test_adev_native.py
    - extensions/data-migration/engine/backends/tests/test_beads.py
    - extensions/data-migration/engine/backends/tests/test_metadata.py
    - extensions/data-migration/engine/backends/tests/test_metadata_opacity.py
    - extensions/data-migration/engine/backends/types.py
  computed-at: "2026-06-23T14:35:13.691Z"
---

# Live Spec: EntityRecord metadata bag

<!-- APPROVAL GATE: adding a field to backends.EntityRecord is a backend-record change that
     Requires Human Approval (constitution Architecture Boundaries). This spec may be authored
     and reviewed now; implementation must not land until the gate is approved and the
     task-backends charter's EntityRecord shape is updated in the same change. -->

Adds one open, opaque `metadata: dict` field to the canonical `backends.EntityRecord` so any
consumer can attach arbitrary per-entity / per-type data (migration class, source provenance,
deployment status, …) without further interface changes. The engine never interprets the bag;
only consumers and the inventory layer's config read it. This is the single, one-time record
change that unblocks precedence/conflict/scoring as later metadata conventions.

## Behavioral Contract

`EntityRecord` gains `metadata: dict` defaulting to `{}`. The field round-trips verbatim
through every backend adapter and through the inventory store. The engine treats it as opaque:
no engine code branches on its keys. Records authored before the field tolerate its absence
(read as `{}`), preserving backward compatibility.

## System Constitution Reference

- **Principle 3 — Backend-agnostic by contract.** One generic bag replaces N project-specific
  fields; the engine stays vendor-neutral and never reads the keys.
- **Principle 4 — Credentials by name only.** `metadata` is opaque and (via the inventory store)
  git-tracked; consumers MUST put credential **names**, never literal secrets, in the bag. The
  spec documents this; the engine cannot validate opaque values.
- **Principle 6 — Fail visibly.** A non-JSON-serializable metadata value is rejected with a
  named error, never silently coerced or dropped.
- **Architecture Boundaries.** Changing a backend record shape Requires Human Approval — this
  spec is gated; the `task-backends` charter's `EntityRecord` is updated in the same change.

## Actionable Task Map

| Task | Description | Complexity |
|------|-------------|------------|
| Add `metadata` field | `metadata: dict = field(default_factory=dict)` on `EntityRecord` | S |
| Adapter round-trip | Persist + serve `metadata` in every adapter (fake, adev-native, beads, json) | M |
| Serialization guard | Reject non-JSON-serializable metadata with `INVALID_METADATA` | S |
| Opacity assertion | Test/guard that no engine module reads `metadata` keys | S |
| Back-compat | Records lacking the field load as `{}` | S |
| task-backends charter update | Reflect the new field in the sibling charter (same change) | S |

## Visual Expectations

None — data-model change with no UI surface.

## Acceptance Criteria

- [ ] `EntityRecord(...)` without `metadata` yields `metadata == {}`.
- [ ] Every adapter round-trips a populated `metadata` dict losslessly (persist → list → equal).
- [ ] A non-JSON-serializable value raises `INVALID_METADATA` on persist.
- [ ] No engine module branches on `metadata` keys (opacity verified).
- [ ] Records persisted before the field load with `metadata == {}` (back-compat).
- [ ] `task-backends` charter updated to include the field; quality gates pass; approval gate
      recorded as satisfied before merge.

## Preconditions

- The approval gate (backend-record change) has been granted before implementation.
- All backend adapters are reachable to add round-trip coverage.

## Behaviors

- **When** an `EntityRecord` is constructed without `metadata`, **then** `metadata` is `{}`.
- **When** an adapter persists an entity carrying `metadata`, **then** `list_entities` returns
  the same `metadata` verbatim (lossless round-trip), including nested JSON-serializable values.
- **When** `metadata` holds a non-JSON-serializable value, **then** persist fails with
  `INVALID_METADATA` naming the offending key.
- **When** engine code computes frontier/phase/driver resolution, **then** it never reads any
  `metadata` key (the bag is opaque to the engine).
- **When** a pre-existing record without the field is loaded, **then** it reads as `metadata = {}`.

## Postconditions

- The canonical record shape carries `metadata`; all adapters round-trip it.
- The engine's behavior is unchanged for any input (the field is additive + opaque).

## Error Cases

| Condition | Expected behavior | Exit code |
|-----------|-------------------|-----------|
| Non-JSON-serializable metadata value on persist | `INVALID_METADATA` naming the key | 2 |
| Adapter cannot store metadata (storage failure) | named adapter error; nothing partially written | 2 |
| Missing field on legacy record | loaded as `{}` (no error) | 0 |
