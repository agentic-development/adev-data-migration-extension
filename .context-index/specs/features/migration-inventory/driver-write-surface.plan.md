# Implementation Plan: Controlled driver write surface (set-metadata / add-dep / remove-dep)

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-inventory/charter.md
> **Spec:** .context-index/specs/features/migration-inventory/driver-write-surface.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-23)
> **Platform:** Python 3.11+ (stdlib-first engine), pytest

**Goal:** Add the sanctioned single-writer CLI write surface — `set-metadata <id> key=value`, `add-dep <from> <to>`, `remove-dep <from> <to>` — so drivers and the engine mutate inventory metadata and dependency topology only through the inventory store: validated, cycle-safe, idempotent, atomically flushed to canonical JSONL.

**Architecture:** A new `inventory/write_cli.py` module mirrors the existing `query_cli.py` shape (argparse subcommands, `--project-root`/`--store-dir`/`--dry-run`, JSON-on-stdout, named-error→exit-code map) and a thin `bin/inventory_write.py` shim mirrors `bin/inventory_query.py`. All mutations read the current record set via `InventoryStore.read()`, apply the change in memory to `StoreRecord`s, and persist via the existing single-writer `InventoryStore.write()` (which already does duplicate-detection, `INVALID_METADATA` serializability guard, atomic temp+rename, and inherits the store's four-path `PATH_ESCAPE` safety) — so this spec adds **no separate path handling**. `add-dep` builds a candidate edge set (existing edges + the proposed edge) and runs the backend's `detect_cycle()` (reusing the typed-node graph / `dependency_graph.detect_cycle`) **before** any write, rejecting cycle-creating edges with `DEPENDENCY_CYCLE` and writing nothing. Two new named codes are added to `inventory/errors.py`: `DEPENDENCY_CYCLE` (re-exported from `lifecycle_errors` for surface consistency) and `METADATA_SECRET_SUSPECTED`. `set-metadata` parses `value` as a **bounded** JSON literal (`json.loads` with a `parse_constant` that rejects `Infinity`/`NaN`/`-Infinity`, plus max-byte-length + max-nesting-depth guards) falling back to a string, and runs a high-confidence secret heuristic before write (Principle 4).

---

## File Structure

**Create:**
- `extensions/data-migration/engine/inventory/write_cli.py` — the multi-verb write CLI module (`set-metadata`/`add-dep`/`remove-dep`); argv parsing, dispatch, bounded JSON value parse, secret heuristic, JSON summary, exit-code map.
- `extensions/data-migration/engine/bin/inventory_write.py` — thin executable shim delegating to `inventory.write_cli.main` (mirrors `bin/inventory_query.py`).
- `extensions/data-migration/engine/tests/test_inventory_write_cli.py` — unit tests: set-metadata JSON-vs-string parse, add/remove idempotency, ENTITY_NOT_FOUND, dry-run, malformed `key=value`, summary shape.
- `extensions/data-migration/engine/tests/test_inventory_write_cycle.py` — cycle-guard tests: add-dep rejects a cycle-creating edge (`DEPENDENCY_CYCLE`, nothing written); a non-cycle edge succeeds.
- `extensions/data-migration/engine/tests/test_inventory_write_bounds.py` — bounded-value tests: Infinity/NaN/-Infinity rejected (`INVALID_METADATA`), over-byte-length and over-nesting-depth rejected, secret-pattern rejected (`METADATA_SECRET_SUSPECTED`).
- `extensions/data-migration/engine/tests/test_inventory_write_atomicity.py` — atomicity: a simulated mid-write failure leaves the prior committed JSONL intact.
- `extensions/data-migration/engine/tests/test_inventory_write_fixture_target.py` — fixture-target: run each write verb against the `adev-migrations-eval` fixture entities (skip-if-absent guard, mirroring `test_inventory_query_fixture_target.py`).

**Modify:**
- `extensions/data-migration/engine/inventory/errors.py:28-63` — add `DEPENDENCY_CYCLE` (re-exported from `lifecycle_errors`) and `METADATA_SECRET_SUSPECTED` named codes to the constants block and `__all__`.
- `extensions/data-migration/engine/inventory/__init__.py:10-41` — re-export the two new codes alongside the existing surface.

**Reference (read, do not modify):**
- `extensions/data-migration/engine/inventory/query_cli.py` — the CLI shape to mirror (argparse `_common`, `_require_node`/`ENTITY_NOT_FOUND` probe, `main()` error→exit map, JSON emit).
- `extensions/data-migration/engine/inventory/store.py:202-217` — `InventoryStore.write()`, the single-writer atomic-flush path every verb persists through.
- `extensions/data-migration/engine/inventory/record.py:62-118` — `StoreRecord` shape + canonical serializer + the existing `INVALID_METADATA` serializability guard.
- `extensions/data-migration/engine/inventory/backends/base.py:65-67` — `GraphBackend.detect_cycle()` contract (raises `DEPENDENCY_CYCLE`, bounded members).
- `extensions/data-migration/engine/dependency_graph.py:120-153` — `detect_cycle(edges)` and the `DependencyEdge`/bounded-member precedent for the candidate-graph check.
- `extensions/data-migration/engine/inventory/backends/stdlib.py:100-102` — how the backend wraps `dependency_graph.detect_cycle` over `(downstream, upstream)` edges.
- `extensions/data-migration/engine/bin/inventory_query.py` — the executable-shim pattern to mirror for `bin/inventory_write.py`.
- `extensions/data-migration/engine/tests/test_inventory_query_fixture_target.py` — the fixture-target harness pattern (`FIXTURE_ROOT`, skip-if-absent, materialize `inventory.jsonl` in `tmp_path`).

## Context Packets

### Task 1 Context (named codes: DEPENDENCY_CYCLE + METADATA_SECRET_SUSPECTED)
- Spec: Error Cases rows 2 & 4; System Constitution Reference (Principle 4, Principle 6)
- Charter: `migration-inventory/charter.md` (capability: Controlled driver write surface)
- Source: `inventory/errors.py` (full), `inventory/__init__.py` (re-export block)
- Reference: `lifecycle_errors.py:70` (canonical `DEPENDENCY_CYCLE` constant to re-export, not re-derive)
- Constitution: Principle 6 (one named code per failure, matched by code not message)

### Task 2 Context (write CLI scaffold + dispatch + summary + exit map)
- Spec: Behavioral Contract (verb list, JSON summary, exit 0/2); Coding Standards (argv, --dry-run, named errors)
- Source: `inventory/query_cli.py` (full — `_build_parser`/`_common`/`main`/`_require_node` patterns to mirror)
- Reference: `inventory/__main__.py` (the simpler import/flush/read shim for summary/main shape)
- Test: `tests/test_inventory_write_cli.py` (new)
- Constitution: Principle 2 (disk is truth — read store fresh each invocation)

### Task 3 Context (set-metadata: bounded JSON-or-string value parse)
- Spec: Behavioral Contract (bounded `json.loads`, `parse_constant` rejecting Inf/NaN/-Inf, max byte-length + nesting depth → `INVALID_METADATA`); Behaviors 1-2; AC 1-2
- Source: `inventory/write_cli.py` (Task 2 scaffold), `inventory/record.py:77-106` (existing `_validate_metadata` + canonical serialize the write flows into)
- Reference: `inventory/store.py:202-217` (`write()` persists + re-flushes)
- Test: `tests/test_inventory_write_cli.py`, `tests/test_inventory_write_bounds.py`
- Constitution: Principle 6 (over-bounds fails visibly, no silent partial coercion)

### Task 4 Context (set-metadata: credentials-by-name secret heuristic)
- Spec: Behavioral Contract (`set-metadata` MUST be credentials-by-name; SHOULD fail `METADATA_SECRET_SUSPECTED` on high-confidence pattern); Error Cases row 4
- Source: `inventory/write_cli.py`
- Reference: `inventory/record.py:1-19` (the "metadata is git-tracked + opaque → names not secrets" doc rationale), `skills/migrate-orchestrate/orchestrate.py` (existing secret-pattern precedent in the repo)
- Test: `tests/test_inventory_write_bounds.py`
- Constitution: Principle 4 (credentials by name only — never an inlined literal token)

### Task 5 Context (add-dep / remove-dep: idempotent edge mutation)
- Spec: Behaviors 3, 5; AC 3-4; Error Cases row "Re-add existing / remove missing edge → no-op"
- Source: `inventory/write_cli.py`, `inventory/record.py:62-74` (`StoreRecord.upstreams` is the edge store)
- Reference: `inventory/store.py:202-217` (`write()` flush)
- Test: `tests/test_inventory_write_cli.py`
- Constitution: Principle 2 (idempotent on replay)

### Task 6 Context (add-dep cycle guard)
- Spec: Behavior 4; AC 5; Error Cases row 2
- Source: `inventory/write_cli.py`
- Reference: `inventory/backends/base.py:65-67` (`detect_cycle` contract), `inventory/backends/stdlib.py:100-102` (candidate-edge → `dependency_graph.detect_cycle` wrap), `dependency_graph.py:120-153` (bounded members)
- Test: `tests/test_inventory_write_cycle.py`
- Constitution: Principle 6 (reject + write nothing, never silent partial)

### Task 7 Context (ENTITY_NOT_FOUND + atomicity, inherited from store)
- Spec: Behaviors 6, 8; AC 6, 8; Error Cases rows 1 & "Store path escapes" (inherited `PATH_ESCAPE`)
- Source: `inventory/write_cli.py`
- Reference: `inventory/query_cli.py:270-273` (`_require_node`/`ENTITY_NOT_FOUND` probe to mirror), `inventory/store.py:202-217` (atomic temp+rename via `write()`/`_guard_write_leaf`)
- Test: `tests/test_inventory_write_cli.py`, `tests/test_inventory_write_atomicity.py`
- Constitution: Principle 2 (atomicity — prior committed JSONL intact on mid-write failure)

### Task 8 Context (fixture-target acceptance)
- Spec: AC 9 (fixture-target checks; quality gates pass); charter Quality Attributes fixture-target row
- Source: `bin/inventory_write.py` (new shim — the named entrypoint the fixture test invokes)
- Reference: `tests/test_inventory_query_fixture_target.py` (`FIXTURE_ROOT`, skip-if-absent, `tmp_path` JSONL materialization)
- Test: `tests/test_inventory_write_fixture_target.py` (new)

## Parallelization

- Group A (foundation, sequential): Task 1 (named codes) → Task 2 (CLI scaffold). Task 2 imports the Task 1 codes.
- Group B (after A, share `write_cli.py` — sequential): Task 3 (set-metadata parse) → Task 4 (secret heuristic) → Task 5 (add/remove-dep) → Task 6 (cycle guard) → Task 7 (not-found + atomicity). All edit the same new module, so they are ordered, not parallel.
- Group C (after B): Task 8 (fixture-target + bin shim) — depends on the full verb surface existing.

Group A and the test files are the only safely-parallel split; the verb tasks (3-7) serialize on the single new module file.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Add `DEPENDENCY_CYCLE` + `METADATA_SECRET_SUSPECTED` named codes | small | unit | — | 0 create, 2 modify |
| 2 | Write CLI scaffold (argv, dispatch, JSON summary, exit map) | medium | unit | Task 1 | 2 create, 0 modify |
| 3 | `set-metadata` bounded JSON-or-string value parse | medium | unit | Task 2 | 1 create, 1 modify |
| 4 | `set-metadata` credentials-by-name secret heuristic | small | unit | Task 3 | 0 create, 1 modify |
| 5 | `add-dep` / `remove-dep` idempotent edge mutation | medium | unit | Task 2 | 0 create, 1 modify |
| 6 | `add-dep` cycle guard (reject before write) | medium | unit | Task 5 | 0 create, 1 modify |
| 7 | `ENTITY_NOT_FOUND` probe + atomicity coverage | small | unit | Task 3, Task 5 | 1 create, 0 modify |
| 8 | Fixture-target acceptance + `bin` shim | medium | unit | Task 4, Task 6, Task 7 | 1 create, 0 modify |

All tasks tag `[specialist: none]` (the manifest declares no specialists). All resolve to the `unit` strategy (fallback — no `test_strategies` configured, no `infra_requirements:` in the spec), so no Strategy Summary or Test Infrastructure Requirements section is emitted.

---

## Task Structure

### Task 1: Add `DEPENDENCY_CYCLE` + `METADATA_SECRET_SUSPECTED` named codes [specialist: none]

**Charter capability:** Controlled driver write surface (single-writer write verbs)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/inventory/errors.py:28-63`
- Modify: `extensions/data-migration/engine/inventory/__init__.py:10-41`
- Test: `extensions/data-migration/engine/tests/test_inventory_write_cli.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_write_cli.py` (the error-code import assertions seed this file; the full CLI suite arrives in later tasks).

**Context to load:**
- `inventory/errors.py` (full — the constants block + `__all__` to extend)
- `lifecycle_errors.py:70` (the canonical `DEPENDENCY_CYCLE` string to re-export, not re-derive)

- [ ] **Write failing test**

```python
def test_inventory_exports_cycle_and_secret_codes():
    from inventory.errors import DEPENDENCY_CYCLE, METADATA_SECRET_SUSPECTED
    assert DEPENDENCY_CYCLE == "DEPENDENCY_CYCLE"
    assert METADATA_SECRET_SUSPECTED == "METADATA_SECRET_SUSPECTED"
    import inventory
    assert inventory.DEPENDENCY_CYCLE == "DEPENDENCY_CYCLE"
    assert inventory.METADATA_SECRET_SUSPECTED == "METADATA_SECRET_SUSPECTED"
```

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_cli.py`
Expected: FAIL — `ImportError: cannot import name 'METADATA_SECRET_SUSPECTED'`

- [ ] **Implement**

In `inventory/errors.py`, re-export the canonical cycle code from `lifecycle_errors` (do not re-derive the string) and add the secret code; extend `__all__`:

```python
from lifecycle_errors import DEPENDENCY_CYCLE  # canonical engine-wide code

METADATA_SECRET_SUSPECTED = "METADATA_SECRET_SUSPECTED"
```

In `inventory/__init__.py`, import + re-export both in the existing `from .errors import (...)` block and `__all__`.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_cli.py`
Expected: PASS

- [ ] **Commit**

Branch (if not already created): `feat/migration-inventory/driver-write-surface`

```bash
git add extensions/data-migration/engine/inventory/errors.py extensions/data-migration/engine/inventory/__init__.py extensions/data-migration/engine/tests/test_inventory_write_cli.py
git commit -m "feat(migration-inventory): add cycle + secret named codes for write surface"
```

---

### Task 2: Write CLI scaffold (argv, dispatch, JSON summary, exit map) [specialist: none]

**Charter capability:** Controlled driver write surface
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Create: `extensions/data-migration/engine/inventory/write_cli.py`
- Create: `extensions/data-migration/engine/bin/inventory_write.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_write_cli.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_write_cli.py`

**Context to load:**
- `inventory/query_cli.py` (full — `_build_parser`/`_common`/`main`/error-map to mirror)
- `inventory/__main__.py` (the simpler summary+main shape)
- `bin/inventory_query.py` (the shim pattern)

- [ ] **Write failing test**

```python
def test_unknown_verb_is_usage_error(capsys):
    from inventory.write_cli import main
    rc = main(["bogus-verb"])
    assert rc == 2  # argparse usage error

def test_set_metadata_emits_json_summary(tmp_path, capsys):
    # seed a minimal store
    _seed_store(tmp_path, [("table:a", "table", [])])
    from inventory.write_cli import main
    rc = main(["set-metadata", "table:a", "owner=team", "--project-root", str(tmp_path)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["operation"] == "set-metadata"
    assert out["id"] == "table:a"
    assert out["dry_run"] is False
```

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_cli.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'inventory.write_cli'`

- [ ] **Implement**

Create `inventory/write_cli.py` mirroring `query_cli.py`: argparse with three subparsers (`set-metadata <id> key=value`, `add-dep <from> <to>`, `remove-dep <from> <to>`), the shared `_common` flags (`--project-root`, `--store-dir`, `--dry-run`), a `run(args)` that builds the `InventoryStore`, dispatches the verb (stub the verb bodies to raise `NotImplementedError` for now — bodies land in Tasks 3/5), prints a `json.dumps(summary, sort_keys=True)` summary, and a `main()` mapping `StoreError`/`PathEscape`/`LifecycleError` to their exit codes (argparse handles unknown verb → exit 2). Create `bin/inventory_write.py` as the path-inserting shim delegating to `inventory.write_cli.main` (copy of `bin/inventory_query.py`).

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_cli.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/write_cli.py extensions/data-migration/engine/bin/inventory_write.py extensions/data-migration/engine/tests/test_inventory_write_cli.py
git commit -m "feat(migration-inventory): scaffold inventory write CLI (verbs + dispatch + exit map)"
```

---

### Task 3: `set-metadata` bounded JSON-or-string value parse [specialist: none]

**Charter capability:** Controlled driver write surface
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Modify: `extensions/data-migration/engine/inventory/write_cli.py`
- Create: `extensions/data-migration/engine/tests/test_inventory_write_bounds.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_write_cli.py`, `extensions/data-migration/engine/tests/test_inventory_write_bounds.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_write_bounds.py`

**Context to load:**
- Spec: Behavioral Contract (bounded `json.loads`, reject Inf/NaN/-Inf, max byte-length + nesting depth)
- `inventory/record.py:77-106` (existing `_validate_metadata` + canonical serialize the value flows into)
- `inventory/store.py:202-217` (`write()` persists)

- [ ] **Write failing test**

```python
def test_value_parsed_as_json_literal_when_valid(tmp_path, capsys):
    _seed_store(tmp_path, [("table:a", "table", [])])
    main(["set-metadata", "table:a", "rows=42", "--project-root", str(tmp_path)])
    rec = _read_record(tmp_path, "table:a")
    assert rec["metadata"]["rows"] == 42  # int, not "42"

def test_value_stored_as_string_when_not_json(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    main(["set-metadata", "table:a", "owner=team-x", "--project-root", str(tmp_path)])
    assert _read_record(tmp_path, "table:a")["metadata"]["owner"] == "team-x"

def test_infinity_nan_rejected(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    for bad in ("Infinity", "NaN", "-Infinity"):
        rc = main(["set-metadata", "table:a", f"x={bad}", "--project-root", str(tmp_path)])
        assert rc == 2  # INVALID_METADATA — not stored as a float

def test_oversize_value_rejected(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    huge = '"' + "x" * 100_000 + '"'
    rc = main(["set-metadata", "table:a", f"big={huge}", "--project-root", str(tmp_path)])
    assert rc == 2  # INVALID_METADATA (byte-length bound)

def test_deep_nesting_rejected(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    deep = "[" * 200 + "]" * 200
    rc = main(["set-metadata", "table:a", f"d={deep}", "--project-root", str(tmp_path)])
    assert rc == 2  # INVALID_METADATA (nesting-depth bound)

def test_malformed_key_value_is_usage_error(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["set-metadata", "table:a", "no-equals", "--project-root", str(tmp_path)])
    assert rc == 2
```

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_bounds.py`
Expected: FAIL — `NotImplementedError` (stub) / wrong stored type

- [ ] **Implement**

In `write_cli.py`, implement the `set-metadata` body: split the positional on the first `=` (usage error naming the token if no `=`), then parse the value with a bounded `_parse_value`:
- reject the raw value if `len(value.encode("utf-8")) > MAX_VALUE_BYTES` → `StoreError(INVALID_METADATA, key)`;
- `json.loads(value, parse_constant=_reject_constant)` where `_reject_constant` raises for `Infinity`/`-Infinity`/`NaN`;
- after a successful parse, walk the parsed object iteratively to enforce `MAX_NESTING_DEPTH` (raise `INVALID_METADATA` over-depth);
- on any `json.JSONDecodeError`, fall back to storing the raw string (this is the "else string" branch — a bare word is a string).
Then read the target record, set `metadata[key]`, and persist via `store.write(records)` (which re-runs the store-level serializability guard and atomic flush). Emit the summary `{operation, id, key, value_type: "json"|"string", dry_run, changed}`; on `--dry-run` report the intended change and call nothing that writes.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_bounds.py extensions/data-migration/engine/tests/test_inventory_write_cli.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/write_cli.py extensions/data-migration/engine/tests/test_inventory_write_bounds.py
git commit -m "feat(migration-inventory): set-metadata bounded JSON-or-string value parse"
```

---

### Task 4: `set-metadata` credentials-by-name secret heuristic [specialist: none]

**Charter capability:** Controlled driver write surface (Principle 4 enforcement)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 3
**Files:**
- Modify: `extensions/data-migration/engine/inventory/write_cli.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_write_bounds.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_write_bounds.py`

**Context to load:**
- Spec: Behavioral Contract (`set-metadata` MUST be credentials-by-name; SHOULD fail `METADATA_SECRET_SUSPECTED`)
- `inventory/record.py:1-19` (the git-tracked + opaque rationale)
- `skills/migrate-orchestrate/orchestrate.py` (existing secret-pattern precedent in the repo)
- Constitution Principle 4

- [ ] **Write failing test**

```python
def test_high_confidence_secret_rejected(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    # high-confidence patterns: AWS key id, bearer-looking token, private key header
    for secret in ("AKIAIOSFODNN7EXAMPLE",
                   "ghp_0123456789abcdef0123456789abcdef0123",
                   "-----BEGIN RSA PRIVATE KEY-----"):
        rc = main(["set-metadata", "table:a", f"cred={secret}",
                   "--project-root", str(tmp_path)])
        assert rc == 2  # METADATA_SECRET_SUSPECTED — nothing written
    assert _read_record(tmp_path, "table:a")["metadata"] == {}

def test_env_var_name_is_allowed(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["set-metadata", "table:a", "cred_env=AWS_SECRET_ACCESS_KEY",
               "--project-root", str(tmp_path)])
    assert rc == 0  # a NAME, not a literal — allowed
    assert _read_record(tmp_path, "table:a")["metadata"]["cred_env"] == "AWS_SECRET_ACCESS_KEY"
```

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_bounds.py`
Expected: FAIL — secret value is stored (no heuristic yet)

- [ ] **Implement**

In `write_cli.py`, add a `_suspect_secret(value: str) -> bool` checking a small set of **high-confidence** patterns only (AWS access-key id `AKIA[0-9A-Z]{16}`, GitHub `ghp_`/`gho_` tokens, PEM `-----BEGIN ... PRIVATE KEY-----`, long high-entropy base64-ish blobs) — deliberately conservative to avoid false positives on env-var names. Run it on the parsed string value before write; on a match raise `StoreError(METADATA_SECRET_SUSPECTED, key)` (exit 2), writing nothing. The error message is bounded via the existing `bound_echo` and never echoes the suspected value verbatim.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_bounds.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/write_cli.py extensions/data-migration/engine/tests/test_inventory_write_bounds.py
git commit -m "feat(migration-inventory): set-metadata secret heuristic (credentials-by-name)"
```

---

### Task 5: `add-dep` / `remove-dep` idempotent edge mutation [specialist: none]

**Charter capability:** Controlled driver write surface
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Modify: `extensions/data-migration/engine/inventory/write_cli.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_write_cli.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_write_cli.py`

**Context to load:**
- Spec: Behaviors 3, 5; AC 3-4
- `inventory/record.py:62-74` (`StoreRecord.upstreams` is the edge store; `add-dep from to` ⇒ `to` added to `from`.upstreams)
- `inventory/store.py:202-217` (`write()` flush)

- [ ] **Write failing test**

```python
def test_add_dep_adds_edge(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", []), ("table:b", "table", [])])
    rc = main(["add-dep", "table:a", "table:b", "--project-root", str(tmp_path)])
    assert rc == 0
    assert "table:b" in _read_record(tmp_path, "table:a")["upstreams"]

def test_add_dep_existing_is_noop(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", ["table:b"]), ("table:b", "table", [])])
    rc = main(["add-dep", "table:a", "table:b", "--project-root", str(tmp_path)])
    assert rc == 0  # idempotent no-op
    assert _read_record(tmp_path, "table:a")["upstreams"] == ["table:b"]

def test_remove_dep_removes_edge(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", ["table:b"]), ("table:b", "table", [])])
    rc = main(["remove-dep", "table:a", "table:b", "--project-root", str(tmp_path)])
    assert rc == 0
    assert _read_record(tmp_path, "table:a")["upstreams"] == []

def test_remove_dep_missing_is_noop(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", []), ("table:b", "table", [])])
    rc = main(["remove-dep", "table:a", "table:b", "--project-root", str(tmp_path)])
    assert rc == 0  # idempotent no-op

def test_add_dep_dry_run_writes_nothing(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", []), ("table:b", "table", [])])
    main(["add-dep", "table:a", "table:b", "--dry-run", "--project-root", str(tmp_path)])
    assert _read_record(tmp_path, "table:a")["upstreams"] == []
```

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_cli.py`
Expected: FAIL — `NotImplementedError` (stub)

- [ ] **Implement**

In `write_cli.py`, implement `add-dep`/`remove-dep`: read records, locate the `from` record (`ENTITY_NOT_FOUND` handled in Task 7), and for `add-dep` append `to` to `from`.upstreams (no-op + exit 0 if already present); for `remove-dep` drop `to` if present (no-op + exit 0 if absent). Persist via `store.write(records)`. On `--dry-run` report `{operation, from, to, would_change}` and write nothing. Emit `{operation, "from": ..., "to": ..., changed, dry_run}` summary.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_cli.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/write_cli.py extensions/data-migration/engine/tests/test_inventory_write_cli.py
git commit -m "feat(migration-inventory): idempotent add-dep / remove-dep edge verbs"
```

---

### Task 6: `add-dep` cycle guard (reject before write) [specialist: none]

**Charter capability:** Controlled driver write surface (cycle safety, Principle 6)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 5
**Files:**
- Modify: `extensions/data-migration/engine/inventory/write_cli.py`
- Create: `extensions/data-migration/engine/tests/test_inventory_write_cycle.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_write_cycle.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_write_cycle.py`

**Context to load:**
- Spec: Behavior 4; AC 5; Error Cases row 2
- `inventory/backends/stdlib.py:100-102` (candidate-edge → `dependency_graph.detect_cycle` wrap; edges are `(downstream, upstream)`)
- `dependency_graph.py:120-153` (`detect_cycle(edges)`, bounded members ≤10), `inventory/backends/base.py:65-67`

- [ ] **Write failing test**

```python
def test_add_dep_rejects_self_cycle(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["add-dep", "table:a", "table:a", "--project-root", str(tmp_path)])
    assert rc == 2  # DEPENDENCY_CYCLE; nothing written
    assert _read_record(tmp_path, "table:a")["upstreams"] == []

def test_add_dep_rejects_two_node_cycle(tmp_path):
    # a depends on b already; adding b->a closes the cycle
    _seed_store(tmp_path, [("table:a", "table", ["table:b"]), ("table:b", "table", [])])
    rc = main(["add-dep", "table:b", "table:a", "--project-root", str(tmp_path)])
    assert rc == 2  # DEPENDENCY_CYCLE; nothing written
    assert _read_record(tmp_path, "table:b")["upstreams"] == []

def test_add_dep_non_cycle_succeeds(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", []), ("table:b", "table", []),
                           ("table:c", "table", [])])
    assert main(["add-dep", "table:a", "table:b", "--project-root", str(tmp_path)]) == 0
    assert main(["add-dep", "table:b", "table:c", "--project-root", str(tmp_path)]) == 0
```

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_cycle.py`
Expected: FAIL — the cycle edge is written / no `DEPENDENCY_CYCLE`

- [ ] **Implement**

In `add-dep`, **before** persisting, build the candidate edge set = existing edges (each record's `(record.id, upstream)` as `(downstream, upstream)`) plus the proposed `(from, to)` edge, then run the cycle check by constructing the `InventoryGraph`/backend over the candidate set (or directly `dependency_graph.detect_cycle([DependencyEdge(from_=d, to=u) ...])`, mirroring `stdlib.detect_cycle`). A `LifecycleError(DEPENDENCY_CYCLE, ...)` propagates to `main()` → exit 2, and **no write occurs** because the check precedes `store.write`. A self-edge (`from == to`) is a one-node cycle and is rejected the same way.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_cycle.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/write_cli.py extensions/data-migration/engine/tests/test_inventory_write_cycle.py
git commit -m "feat(migration-inventory): add-dep cycle guard (reject cycle-creating edges)"
```

---

### Task 7: `ENTITY_NOT_FOUND` probe + atomicity coverage [specialist: none]

**Charter capability:** Controlled driver write surface (fail-visibly + atomic single-writer)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 3, Task 5
**Files:**
- Modify: `extensions/data-migration/engine/inventory/write_cli.py`
- Create: `extensions/data-migration/engine/tests/test_inventory_write_atomicity.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_write_cli.py`, `extensions/data-migration/engine/tests/test_inventory_write_atomicity.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_write_atomicity.py`

**Context to load:**
- Spec: Behaviors 6, 8; AC 6, 8; Error Cases rows 1 & path-escape
- `inventory/query_cli.py:270-273` (`_require_node`/`ENTITY_NOT_FOUND` probe to mirror)
- `inventory/store.py:103-117,202-217` (atomic temp+rename via `write()`/`_guard_write_leaf` — inherited)

- [ ] **Write failing test**

```python
def test_set_metadata_missing_entity(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["set-metadata", "table:ghost", "k=v", "--project-root", str(tmp_path)])
    assert rc == 2  # ENTITY_NOT_FOUND

def test_add_dep_missing_from(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["add-dep", "table:ghost", "table:a", "--project-root", str(tmp_path)])
    assert rc == 2  # ENTITY_NOT_FOUND naming the missing id

def test_add_dep_missing_to(tmp_path):
    _seed_store(tmp_path, [("table:a", "table", [])])
    rc = main(["add-dep", "table:a", "table:ghost", "--project-root", str(tmp_path)])
    assert rc == 2  # ENTITY_NOT_FOUND naming the missing id

def test_failed_write_leaves_prior_jsonl_intact(tmp_path, monkeypatch):
    _seed_store(tmp_path, [("table:a", "table", []), ("table:b", "table", [])])
    before = (tmp_path / "inventory" / "inventory.jsonl").read_bytes()
    # force the atomic rename to fail mid-write
    import inventory.jsonl_io as jio
    monkeypatch.setattr(jio.os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("boom")))
    with pytest.raises(OSError):
        main(["set-metadata", "table:a", "k=v", "--project-root", str(tmp_path)])
    after = (tmp_path / "inventory" / "inventory.jsonl").read_bytes()
    assert after == before  # prior committed JSONL intact
```

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_atomicity.py`
Expected: FAIL — missing target not detected / no `ENTITY_NOT_FOUND`

- [ ] **Implement**

In `write_cli.py`, add a `_require_entity(records, entity_id)` helper (mirroring `query_cli._require_node`) raising `StoreError(ENTITY_NOT_FOUND, entity_id)` when the id is absent from the record set. Call it for the `set-metadata` target and for **both** `from` and `to` in `add-dep`/`remove-dep` (a dep to a non-existent entity is a fail-visible error, not a silent dangling edge). Atomicity itself needs no new code — it is inherited from `InventoryStore.write()`'s temp+rename via `jsonl_io.write_jsonl`; this task only adds the coverage proving the prior file survives a mid-rename failure.

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_atomicity.py extensions/data-migration/engine/tests/test_inventory_write_cli.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/write_cli.py extensions/data-migration/engine/tests/test_inventory_write_atomicity.py
git commit -m "feat(migration-inventory): ENTITY_NOT_FOUND probe + atomicity coverage for write verbs"
```

---

### Task 8: Fixture-target acceptance + `bin` shim [specialist: none]

**Charter capability:** Controlled driver write surface (fixture-target acceptance)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 4, Task 6, Task 7
**Files:**
- Create: `extensions/data-migration/engine/tests/test_inventory_write_fixture_target.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_write_fixture_target.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_write_fixture_target.py`

**Context to load:**
- Spec: AC 9 (fixture-target; quality gates pass); charter Quality Attributes fixture-target row
- `tests/test_inventory_query_fixture_target.py` (the `FIXTURE_ROOT`, skip-if-absent, `tmp_path` materialization harness to mirror)
- `bin/inventory_write.py` (the named entrypoint — verify it is importable/executable)

- [ ] **Write failing test**

```python
@pytest.mark.skipif(not (FIXTURE_ROOT / "dbt_project").exists(),
                    reason="adev-migrations-eval fixture submodule not checked out")
def test_write_verbs_run_against_eval_fixture(tmp_path):
    store_dir = _materialize_fixture(tmp_path)  # mirrors the query fixture harness
    from inventory.write_cli import main
    # set-metadata on a real fixture entity
    assert main(["set-metadata", FIXTURE_ID, "owner=team",
                 "--project-root", str(tmp_path)]) == 0
    # add-dep then remove-dep between two fixture entities, idempotently
    assert main(["add-dep", FIXTURE_ID, FIXTURE_ID_2,
                 "--project-root", str(tmp_path)]) == 0
    assert main(["remove-dep", FIXTURE_ID, FIXTURE_ID_2,
                 "--project-root", str(tmp_path)]) == 0
```

- [ ] **Verify test fails**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_fixture_target.py`
Expected: FAIL (or SKIP if the fixture submodule is absent) — until the harness + verbs resolve

- [ ] **Implement**

Create `test_inventory_write_fixture_target.py` mirroring `test_inventory_query_fixture_target.py`: same `FIXTURE_ROOT`/skip-if-absent guard, materialize the canonical fixture `inventory.jsonl` into `tmp_path`, then run `set-metadata`/`add-dep`/`remove-dep` against real fixture ids and assert exit 0 + the expected post-state. No production code change is expected here; if a verb fails against the fixture, fix the responsible `write_cli.py` body (not this test).

- [ ] **Verify test passes**

Run: `pytest -q extensions/data-migration/engine/tests/test_inventory_write_fixture_target.py`
Expected: PASS (or SKIP when the fixture submodule is not checked out)

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/tests/test_inventory_write_fixture_target.py
git commit -m "test(migration-inventory): fixture-target acceptance for write surface"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/engine/`)
- Lint passes: `ruff check .`
- All acceptance criteria from the spec satisfied:
  - `set-metadata` sets `metadata[key]` + atomic re-flush (Task 3, 7)
  - JSON-literal-or-string value parse, bounded (Task 3)
  - `add-dep`/`remove-dep` add/remove + idempotent no-op (Task 5)
  - `add-dep` cycle → `DEPENDENCY_CYCLE`, nothing written (Task 6)
  - missing target → `ENTITY_NOT_FOUND`, nothing written (Task 7)
  - `--dry-run` writes nothing (Tasks 3, 5)
  - mid-write crash leaves prior JSONL intact (Task 7)
  - fixture-target acceptance (Task 8)
- No constitutional violations: single-writer through the store (Principle 2), credentials-by-name + secret heuristic (Principle 4), named errors + write-nothing-on-reject (Principle 6), vendor-neutral / stdlib-only.
