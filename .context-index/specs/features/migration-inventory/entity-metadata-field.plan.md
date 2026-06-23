
# Implementation Plan: EntityRecord metadata bag

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-inventory/charter.md
> **Spec:** .context-index/specs/features/migration-inventory/entity-metadata-field.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-23) — operator approval-gate GRANTED for the backend-record change
> **Platform:** Python 3.11+ (stdlib-first engine), pytest

**Goal:** Add one open, opaque `metadata: dict` field to the canonical `backends.EntityRecord` and round-trip it losslessly through every backend adapter (fake, adev-native, beads) and the inventory store, with JSON-serializability the only guard and the engine never reading its keys.

**Architecture:** `metadata` is additive and opaque. It joins `backends.EntityRecord` with `field(default_factory=dict)` so legacy construction and legacy persisted records both read as `{}` (back-compat). Each role adapter persists the bag in its own substrate's free-text seam — the fake holds it in memory, the adev-native adapter packs a JSON token into the issue `notes` field (alongside the existing `phase:`/`phase-state:` tokens), and the beads adapter encodes it as a single JSON-bearing `metadata:` label (no free-text field exists on a `br` epic). Serializability is enforced at the canonical record's serialization boundary (and re-asserted at adapter persist) raising `INVALID_METADATA` (exit 2) naming the offending key. The engine's `dependency_graph` reads only `id`/`entity_type`/`upstreams`; an opacity grep-guard test pins that no engine module branches on `metadata`. The inventory store (`inventory/record.py`, the spec's "json" adapter) already carries `metadata` + `INVALID_METADATA`; this plan reuses that contract and adds the missing round-trip coverage rather than re-implementing it.

---

## File Structure

**Modify:**
- `extensions/data-migration/engine/backends/types.py:52-66` — add `metadata: Dict[str, object] = field(default_factory=dict)` to `EntityRecord`; import `Dict`.
- `extensions/data-migration/engine/backends/errors.py:16-33` — add the `INVALID_METADATA = "INVALID_METADATA"` named code (mirrors `inventory/errors.py`).
- `extensions/data-migration/engine/backends/__init__.py:18-51` — re-export `INVALID_METADATA`.
- `extensions/data-migration/engine/backends/fake.py:43-84` — persist `metadata` verbatim on `register_entities` (validate serializability) and return it from `list_entities` (already returns the stored record, so coverage + the persist-time guard are what change).
- `extensions/data-migration/engine/backends/adev_native.py:179-260` — pack/parse a JSON `metadata:` token in the issue `notes` field; round-trip on `register_entities` → `list_entities`; validate serializability before write.
- `extensions/data-migration/engine/backends/beads.py:223-267` — encode `metadata` as a single JSON-bearing `metadata:` label on the epic; reconstruct on `list_entities`; validate serializability before the label enters argv.
- `extensions/data-migration/engine/backends/conformance.py:37-46,137-146` — extend the shared register→list round-trip check to assert `metadata` round-trips losslessly (so all three adapters get the assertion for free).
- `.context-index/specs/features/task-backends/charter.md:62,109,113` — reflect `metadata` in the `EntityRecord` Domain Model row and the `EntitySource`/data-shape interface rows (same change as the code).

**Create:**
- `extensions/data-migration/engine/backends/tests/test_metadata.py` — focused unit tests: default `{}`, lossless round-trip per adapter (incl. nested values), `INVALID_METADATA` naming the key on persist, legacy/missing-field back-compat, and the eval-fixture metadata round-trip (charter fixture-target).
- `extensions/data-migration/engine/backends/tests/test_metadata_opacity.py` — grep-guard asserting no engine module under `engine/` (excluding the adapters/store that legitimately persist it) branches on a `metadata` key.

**Reference (read, do not modify):**
- `extensions/data-migration/engine/inventory/record.py` — the existing `metadata` + `_validate_metadata` + `INVALID_METADATA` contract to mirror (the "json"/store adapter, already done).
- `extensions/data-migration/engine/inventory/jsonl_io.py:51-60` — the `metadata=dict(obj.get("metadata") or {})` legacy-default read pattern to mirror for back-compat.
- `extensions/data-migration/engine/backends/tests/fake_br.py` — the in-memory `br` invoker (labels store) the beads metadata round-trip runs against.
- `extensions/data-migration/engine/backends/tests/scratch_board.py` — the adev-native scratch board harness.
- `extensions/data-migration/engine/dependency_graph.py:34-99` — the engine consumer that must remain metadata-blind (opacity target).

## Context Packets

### Task 1 Context (EntityRecord.metadata + INVALID_METADATA)
- Spec: `entity-metadata-field.spec.md` (Behavioral Contract; Behaviors 1 & 5; AC 1, 5)
- Charter: `migration-inventory/charter.md` (capability: `EntityRecord.metadata` bag)
- Source: `backends/types.py` (full), `backends/errors.py` (full), `backends/__init__.py` (re-export block)
- Reference: `inventory/record.py:62-88` (StoreRecord.metadata + INVALID_METADATA to mirror)
- Test: `backends/tests/test_types.py` (existing EntityRecord cases — extend), `backends/tests/test_metadata.py` (new)
- Constitution: Principle 3 (one generic bag), Principle 6 (fail visibly)

### Task 2 Context (serialization guard)
- Spec: Behavior 3, Error Cases row 1, AC 3
- Source: `backends/types.py`, `backends/errors.py`
- Reference: `inventory/record.py:77-88` (`_validate_metadata` naming the key)
- Test: `backends/tests/test_metadata.py`

### Task 3 Context (fake adapter round-trip)
- Spec: Behavior 2, AC 2
- Source: `backends/fake.py:43-84`
- Test: `backends/tests/test_fake.py` (extend), `backends/tests/test_metadata.py`
- Reference: `backends/conformance.py` (shared round-trip check)

### Task 4 Context (adev-native adapter round-trip)
- Spec: Behavior 2, AC 2
- Source: `backends/adev_native.py:160-260` (notes pack/parse helpers + list_entities + register_entities)
- Test: `backends/tests/test_adev_native.py` (extend), `backends/tests/test_conformance_adev_native.py` (fixture round-trip)
- Reference: `backends/tests/scratch_board.py`
- Constitution: Principle 4 (metadata holds credential names, never literals — opaque, never echoed)

### Task 5 Context (beads adapter round-trip)
- Spec: Behavior 2, AC 2
- Source: `backends/beads.py:223-267` (`_create_epic`, `list_entities`, label helpers)
- Test: `backends/tests/test_beads.py` (extend), `backends/tests/test_conformance_beads.py` (fixture round-trip)
- Reference: `backends/tests/fake_br.py` (label store the round-trip exercises)
- Constitution: Principle 4 (label value validated before argv; metadata holds names not secrets)

### Task 6 Context (shared conformance + fixture round-trip)
- Spec: AC 2; charter Quality Attributes fixture-target row
- Source: `backends/conformance.py:37-46`
- Test: all three `test_conformance_*.py` reuse the extended check automatically

### Task 7 Context (engine opacity guard)
- Spec: Behavior 4, AC 4
- Source: `backends/tests/test_metadata_opacity.py` (new)
- Reference: `engine/dependency_graph.py` (the engine consumer that must not read metadata)
- Constitution: Principle 3 (engine never reads the keys)

### Task 8 Context (task-backends charter update)
- Spec: AC 6, System Constitution Reference (Architecture Boundaries — same-change update)
- Source: `.context-index/specs/features/task-backends/charter.md:62,109,113`

## Parallelization

- Group A (sequential, foundation): Task 1 → Task 2 (shared file `types.py`/`errors.py`).
- Group B (sequential after A): Task 3 → Task 4 → Task 5 (each touches a distinct adapter file but all depend on Task 1's field + Task 2's guard; no file overlap among themselves).
- Group C (after B): Task 6 (conformance) — depends on all adapters carrying metadata.
- Group D (independent of B/C, after A): Task 7 (opacity guard) — only needs the field to exist.
- Group E (independent): Task 8 (charter doc) — no code dependency; should land in the SAME commit/PR per the approval gate.

Tasks 3, 4, 5 touch disjoint files and could run in parallel once Group A lands; they are ordered here only for review clarity.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Add `metadata` field to EntityRecord + `INVALID_METADATA` code [REQUIRES HUMAN APPROVAL — gate granted] | small | unit | — | 0 create, 3 modify |
| 2 | Serialization guard naming the offending key | small | unit | Task 1 | 1 create, 1 modify |
| 3 | Fake adapter metadata round-trip | small | unit | Task 1, Task 2 | 0 create, 1 modify |
| 4 | adev-native adapter metadata round-trip (notes token) | medium | unit | Task 1, Task 2 | 0 create, 1 modify |
| 5 | beads adapter metadata round-trip (JSON label) | medium | unit | Task 1, Task 2 | 0 create, 1 modify |
| 6 | Extend shared conformance round-trip + fixture check | small | unit | Task 3, Task 4, Task 5 | 0 create, 1 modify |
| 7 | Engine opacity grep-guard | small | unit | Task 1 | 1 create, 0 modify |
| 8 | Update task-backends charter (same change) | small | unit | Task 1 | 0 create, 1 modify |

All tasks tag `[specialist: none]` (the manifest declares no specialists). All resolve to the `unit` strategy (fallback — no `test_strategies` configured, no `infra_requirements:` in the spec), so no Strategy Summary or Test Infrastructure Requirements section is emitted.

---

## Task Structure

### Task 1: Add `metadata` field to EntityRecord + `INVALID_METADATA` code [specialist: none] [REQUIRES HUMAN APPROVAL — gate granted]

> The approval gate (a backend-record shape change Requires Human Approval) was GRANTED by the operator and recorded in the review verdict. This task is unblocked.

**Charter capability:** `EntityRecord.metadata` bag (migration-inventory)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/backends/types.py:16,52-66`
- Modify: `extensions/data-migration/engine/backends/errors.py:16-33,37-46`
- Modify: `extensions/data-migration/engine/backends/__init__.py:18-25,44-51`
- Test: `extensions/data-migration/engine/backends/tests/test_metadata.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_metadata.py`

**Context to load:**
- `backends/types.py`, `backends/errors.py`, `backends/__init__.py` (full)
- `inventory/record.py:62-88` (mirror the existing StoreRecord.metadata + INVALID_METADATA contract)

- [ ] **Write failing test**

```python
# extensions/data-migration/engine/backends/tests/test_metadata.py
from backends import errors, types


def test_entity_record_defaults_metadata_to_empty_dict():
    rec = types.EntityRecord(id="model:order_summary", entity_type="model")
    assert rec.metadata == {}


def test_entity_record_carries_populated_metadata():
    md = {"migration_class": "incremental", "source": {"sys": "legacy"}}
    rec = types.EntityRecord(id="model:o", entity_type="model", metadata=md)
    assert rec.metadata == md


def test_invalid_metadata_code_exists_and_is_exported():
    assert errors.INVALID_METADATA == "INVALID_METADATA"
    from backends import INVALID_METADATA  # re-exported at package surface
    assert INVALID_METADATA == "INVALID_METADATA"
```

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/backends/tests/test_metadata.py -q`
Expected: FAIL — `EntityRecord` has no `metadata`; `errors` has no `INVALID_METADATA`.

- [ ] **Implement**

```python
# types.py — add to imports and the EntityRecord dataclass
from typing import Dict, List, Optional  # add Dict

@dataclass
class EntityRecord:
    id: str
    entity_type: str
    upstreams: List[str] = field(default_factory=list)
    phase_status: Optional[str] = None
    state: Optional[str] = None
    blocked_reason: Optional[str] = None
    metadata: Dict[str, object] = field(default_factory=dict)  # opaque, default {}

# errors.py — add the named code (value == identifier, greppable)
INVALID_METADATA = "INVALID_METADATA"

# __init__.py — import + add to __all__
from .errors import (..., INVALID_METADATA, ...)
# and append "INVALID_METADATA" to __all__
```

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/backends/tests/test_metadata.py -q`
Expected: PASS

- [ ] **Commit**

Branch (if not already created): `feat/migration-inventory/entity-metadata-field`

```bash
git add extensions/data-migration/engine/backends/types.py \
        extensions/data-migration/engine/backends/errors.py \
        extensions/data-migration/engine/backends/__init__.py \
        extensions/data-migration/engine/backends/tests/test_metadata.py
git commit -m "feat(migration-inventory): add opaque metadata bag to EntityRecord"
```

### Task 2: Serialization guard naming the offending key [specialist: none]

**Charter capability:** `EntityRecord.metadata` bag
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Modify: `extensions/data-migration/engine/backends/types.py` (add `validate_metadata` helper)
- Test: `extensions/data-migration/engine/backends/tests/test_metadata.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_metadata.py`

**Context to load:**
- `inventory/record.py:77-88` (`_validate_metadata` — mirror it; raise naming the key)
- `backends/types.py`, `backends/errors.py`

- [ ] **Write failing test**

```python
def test_validate_metadata_rejects_non_serializable_naming_the_key():
    bad = {"safe": 1, "obj": object()}  # object() is not JSON-serializable
    with pytest.raises(errors.BackendError) as exc:
        types.validate_metadata(bad)
    assert exc.value.code == errors.INVALID_METADATA
    assert exc.value.exit_code == 2
    assert "obj" in exc.value.message  # the offending key is named


def test_validate_metadata_accepts_nested_json_serializable():
    types.validate_metadata({"a": {"b": [1, 2, {"c": None}]}})  # no raise
```

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/backends/tests/test_metadata.py -q`
Expected: FAIL — `types.validate_metadata` is not defined.

- [ ] **Implement**

```python
# types.py
import json

def validate_metadata(metadata: Dict[str, object]) -> Dict[str, object]:
    """Return metadata unchanged if every value is JSON-serializable.

    Raises BackendError(INVALID_METADATA, <key>) (exit 2) naming the first
    offending key. The bag is never inspected for semantics — only serializability.
    """
    from .errors import INVALID_METADATA  # local import to avoid cycle if any
    for key, value in metadata.items():
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            raise BackendError(INVALID_METADATA, str(key)) from None
    return metadata
```
(Import `BackendError` / `INVALID_METADATA` at module top consistent with existing imports.)

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/backends/tests/test_metadata.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backends/types.py \
        extensions/data-migration/engine/backends/tests/test_metadata.py
git commit -m "feat(migration-inventory): reject non-serializable metadata with INVALID_METADATA"
```

### Task 3: Fake adapter metadata round-trip [specialist: none]

**Charter capability:** Fake adapter (round-trip parity)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1, Task 2
**Files:**
- Modify: `extensions/data-migration/engine/backends/fake.py:43-63`
- Test: `extensions/data-migration/engine/backends/tests/test_metadata.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_metadata.py`

**Context to load:**
- `backends/fake.py:43-84` (register/list; equality drives dedupe — metadata participates)
- `backends/types.py` (`validate_metadata`)

- [ ] **Write failing test**

```python
from backends.fake import FakeBackend

def test_fake_round_trips_metadata_losslessly():
    a = FakeBackend()
    md = {"migration_class": "scd2", "tags": ["a", "b"], "n": {"deep": 1}}
    a.register_entities([types.EntityRecord(id="model:o", entity_type="model", metadata=md)])
    rec = {r.id: r for r in a.list_entities()}["model:o"]
    assert rec.metadata == md

def test_fake_rejects_non_serializable_metadata_on_register():
    a = FakeBackend()
    rec = types.EntityRecord(id="model:o", entity_type="model", metadata={"bad": object()})
    with pytest.raises(errors.BackendError) as exc:
        a.register_entities([rec])
    assert exc.value.code == errors.INVALID_METADATA
    assert "bad" in exc.value.message
```

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/backends/tests/test_metadata.py -q -k fake`
Expected: FAIL — `register_entities` does not validate metadata (the round-trip passes already since the fake stores the record, but the rejection test fails).

- [ ] **Implement**

```python
# fake.py register_entities — validate each entity's metadata in the up-front
# validation loop (beside validate_entity_id), so a bad bag fails before any store:
for ent in entities:
    validate_entity_id(ent.id)
    validate_metadata(ent.metadata)
    for up in ent.upstreams:
        validate_entity_id(up)
```
(Import `validate_metadata` from `.types`. `list_entities` already returns the stored record verbatim — no change needed for the round-trip.)

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/backends/tests/test_metadata.py -q -k fake`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backends/fake.py \
        extensions/data-migration/engine/backends/tests/test_metadata.py
git commit -m "feat(migration-inventory): round-trip metadata through the fake adapter"
```

### Task 4: adev-native adapter metadata round-trip [specialist: none]

**Charter capability:** adev-native adapter (round-trip parity)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1, Task 2
**Files:**
- Modify: `extensions/data-migration/engine/backends/adev_native.py:160-260` (notes pack/parse + register/list)
- Test: `extensions/data-migration/engine/backends/tests/test_adev_native.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_adev_native.py`

**Context to load:**
- `backends/adev_native.py:160-292` (`_parse_notes`, `_render_notes`, `list_entities`, `register_entities`)
- `backends/tests/scratch_board.py` (the test harness)
- Note: the board persists only `title`/`notes`/`dependencies`; metadata MUST ride in `notes`. Pack as a single `metadata:<base64-or-json>` token that survives the existing space-split tokenizer — encode the JSON so it contains no spaces (e.g. `json.dumps(..., separators=(",",":"))` then a single token without whitespace; if whitespace is possible, base64url the compact JSON). Parse it back in `_parse_notes`.

- [ ] **Write failing test**

```python
def test_adev_native_round_trips_metadata(scratch_board):
    backend = AdevNativeBackend(project_root=scratch_board)
    md = {"migration_class": "incremental", "src": {"sys": "legacy"}}
    backend.register_entities([EntityRecord(id="model:o", entity_type="model", metadata=md)])
    rec = {r.id: r for r in backend.list_entities()}["model:o"]
    assert rec.metadata == md
```

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/backends/tests/test_adev_native.py -q -k metadata`
Expected: FAIL — `register_entities` never persists metadata; `list_entities` returns `metadata == {}`.

- [ ] **Implement**

Validate metadata in `register_entities` up-front loop; on create/update, render a metadata token into `notes` (compact, whitespace-free JSON, e.g. base64url of `json.dumps(metadata, separators=(",",":"))` under a `metadata:` token); extend `_parse_notes` to decode it back into the `metadata` dict; populate `EntityRecord(..., metadata=...)` in `list_entities`. Preserve the existing phase/state/reason tokens unchanged.

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/backends/tests/test_adev_native.py -q -k metadata`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backends/adev_native.py \
        extensions/data-migration/engine/backends/tests/test_adev_native.py
git commit -m "feat(migration-inventory): round-trip metadata through the adev-native adapter"
```

### Task 5: beads adapter metadata round-trip [specialist: none]

**Charter capability:** beads adapter (round-trip parity)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1, Task 2
**Files:**
- Modify: `extensions/data-migration/engine/backends/beads.py:223-267` (`_create_epic`, `list_entities`, label helpers)
- Test: `extensions/data-migration/engine/backends/tests/test_beads.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_beads.py`

**Context to load:**
- `backends/beads.py:88-267` (label prefixes, `_create_epic`, `_labels_of`, `list_entities`, `_validate_phase_label` flag-injection pattern)
- `backends/tests/fake_br.py` (label store; `--labels` is CSV — a JSON label value containing a comma would break CSV splitting, so base64url-encode the compact JSON before it becomes the `metadata:` label value)

- [ ] **Write failing test**

```python
def test_beads_round_trips_metadata():
    backend = BeadsBackend(invoker=FakeBr())
    md = {"migration_class": "scd2", "nested": {"k": [1, 2]}}
    backend.register_entities([EntityRecord(id="model:o", entity_type="model", metadata=md)])
    rec = {r.id: r for r in backend.list_entities()}["model:o"]
    assert rec.metadata == md
```

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/backends/tests/test_beads.py -q -k metadata`
Expected: FAIL — metadata is not encoded as a label; `list_entities` returns `{}`.

- [ ] **Implement**

Validate metadata up-front in `register_entities`. Add a `_METADATA_LABEL = "metadata:"` prefix; in `_create_epic`, when metadata is non-empty, append a `metadata:<base64url(compact-json)>` label to the `--labels` CSV (base64url so the value carries no comma/space and passes the same pre-argv safety check as other label values). In `list_entities`, decode the `metadata:` label via `_label_value` back into the dict. Empty metadata writes no label (round-trips as `{}`).

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/backends/tests/test_beads.py -q -k metadata`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backends/beads.py \
        extensions/data-migration/engine/backends/tests/test_beads.py
git commit -m "feat(migration-inventory): round-trip metadata through the beads adapter"
```

### Task 6: Extend shared conformance round-trip + fixture metadata check [specialist: none]

**Charter capability:** Adapter-conformance suite
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 3, Task 4, Task 5
**Files:**
- Modify: `extensions/data-migration/engine/backends/conformance.py:37-46`
- Test: reused automatically by `test_conformance_fake.py`, `test_conformance_adev_native.py`, `test_conformance_beads.py`; add a fixture-metadata assertion to `test_metadata.py`.

**Tests:** `extensions/data-migration/engine/backends/tests/test_metadata.py` + the three conformance modules.

**Context to load:**
- `backends/conformance.py:37-46,137-160`
- `backends/tests/test_conformance_*.py` (`_EVAL_ENTITIES`/`_EVAL_EDGES` fixture set)

- [ ] **Write failing test**

Extend `_check_register_list_round_trip` to register an entity carrying `metadata={"k": {"v": 1}}` and assert `list_entities` returns it verbatim. Add a `test_metadata.py` case that registers the eval-fixture entities (`model:stg_customers/...`, `model:order_summary`) each carrying a `metadata` bag through the fake adapter and asserts lossless round-trip (charter fixture-target).

- [ ] **Verify test fails**

Run: `pytest extensions/data-migration/engine/backends/tests/ -q -k conformance`
Expected: FAIL on any adapter not yet round-tripping metadata (guards regressions across all three).

- [ ] **Implement**

Add the metadata assertion inside `_check_register_list_round_trip` (single edit; all three adapters inherit it). Add the fixture-metadata test to `test_metadata.py`.

- [ ] **Verify test passes**

Run: `pytest extensions/data-migration/engine/backends/tests/ -q`
Expected: PASS (all three conformance suites + metadata tests).

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backends/conformance.py \
        extensions/data-migration/engine/backends/tests/test_metadata.py
git commit -m "test(migration-inventory): assert metadata round-trip in the shared conformance suite"
```

### Task 7: Engine opacity grep-guard [specialist: none]

**Charter capability:** `EntityRecord.metadata` bag (opacity invariant)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Create: `extensions/data-migration/engine/backends/tests/test_metadata_opacity.py`

**Tests:** `extensions/data-migration/engine/backends/tests/test_metadata_opacity.py`

**Context to load:**
- `engine/dependency_graph.py` (must remain metadata-blind)
- The opacity contract: only the adapters (`fake.py`/`adev_native.py`/`beads.py`) and the store persist metadata; no engine module reads its keys.

- [ ] **Write failing test**

```python
# Grep-guard: scan engine source (excluding the adapter/store files that
# legitimately persist the bag, and tests) for any read of a metadata KEY,
# e.g. `.metadata[` or `.metadata.get(`. Assert none exist.
import pathlib, re

ENGINE = pathlib.Path(__file__).resolve().parents[2]  # .../engine
ALLOW = {"backends/fake.py", "backends/adev_native.py", "backends/beads.py"}
KEY_READ = re.compile(r"\.metadata\s*(\[|\.get\()")

def test_no_engine_module_reads_metadata_keys():
    offenders = []
    for p in ENGINE.rglob("*.py"):
        rel = p.relative_to(ENGINE).as_posix()
        if "tests/" in rel or rel.startswith("inventory/") or rel in ALLOW:
            continue
        if KEY_READ.search(p.read_text(encoding="utf-8")):
            offenders.append(rel)
    assert offenders == [], f"engine modules read metadata keys: {offenders}"
```

- [ ] **Verify test fails / passes**

Run: `pytest extensions/data-migration/engine/backends/tests/test_metadata_opacity.py -q`
Expected: PASS immediately (no engine module reads keys today) — this is a guard that FAILS if a future change branches on metadata. Confirm it fails by temporarily adding a `.metadata.get("x")` read to a non-allowed engine file, then remove it.

- [ ] **Implement**

The test itself is the deliverable (no production change). Refine `ALLOW`/exclusions so the guard is precise.

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/backends/tests/test_metadata_opacity.py
git commit -m "test(migration-inventory): grep-guard engine opacity to metadata keys"
```

### Task 8: Update the task-backends charter (same change) [specialist: none]

**Charter capability:** Role interfaces / data shapes (task-backends)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Modify: `.context-index/specs/features/task-backends/charter.md:62,109,113`

**Tests:** none executable — documentation change verified by review. (No test file: this is the one task whose deliverable is a context-index doc; AC 6 requires it land in the SAME change as the field.)

**Context to load:**
- `.context-index/specs/features/task-backends/charter.md` (Domain Model + Interface Contracts)

- [ ] **Edit**

Add `metadata{}` (opaque dict) to the `EntityRecord` Domain Model row (line 62 key-attributes list), to the `EntitySource` interface description (line 109), and to the `EntityRecord`/`DependencyEdge` data-shape row (line 113). Note opacity + credentials-by-name-only (Principle 4): the bag carries credential **names**, never literal secrets.

- [ ] **Verify**

Re-read the charter; confirm the field is documented consistently with `types.py`. Run `pytest extensions/data-migration/engine/backends/tests/ -q` to confirm nothing regressed.

- [ ] **Commit**

```bash
git add .context-index/specs/features/task-backends/charter.md
git commit -m "docs(task-backends): document EntityRecord.metadata bag"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from repo root; the engine suite is under `extensions/data-migration/engine/`)
- Lint passes: `ruff check .`
- All acceptance criteria from the spec satisfied:
  - AC1 default `{}` (Task 1) · AC2 lossless round-trip per adapter (Tasks 3-6) · AC3 `INVALID_METADATA` naming the key (Task 2, exercised per adapter in 3-5) · AC4 opacity (Task 7) · AC5 back-compat / legacy records load as `{}` (Tasks 4-5 decode-absent path; store path already covered by `inventory/jsonl_io`) · AC6 task-backends charter updated in the same change + approval gate recorded (Task 8)
- Charter fixture-target (charter-level, inherited): the eval-fixture entity set round-trips metadata (Task 6).
- Approval gate: the backend-record change was granted by the operator (recorded in the review verdict); Task 8 lands the charter update in the same change before merge.
- No AI-attribution trailers in any commit (constitution Principle 5).
