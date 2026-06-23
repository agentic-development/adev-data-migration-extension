<!-- partial_schema: plan@1 -->

# Implementation Plan: Access-surface guard (centralization invariant enforcement)

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-inventory/charter.md
> **Spec:** .context-index/specs/features/migration-inventory/access-surface-guard.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-23)
> **Platform:** Python 3.11+ (stdlib-first engine), pytest, ruff

**Goal:** Add a build-failing pytest guard that fails if any code outside the inventory store module reads `inventory.db` directly (e.g. `sqlite3.connect` on the DB path) or reads/parses `inventory.jsonl` directly, making "single access surface" a structurally enforced invariant.

**Architecture:** The guard mirrors the existing typed-node chokepoint grep guard (`tests/test_inventory_graph_guard.py`): a pure source-text scanner with an explicitly enumerated allowlist and a non-vacuous positive-control fixture. The allowlist is the inventory store module file(s) that legitimately own SQLite/JSONL access (`inventory/store.py`, `inventory/db.py`, `inventory/jsonl_io.py`); every other engine and skills `.py` file is scanned for forbidden direct access. A precondition audit (Task 1) confirms the real tree already complies — the read CLI, write surface, and `bootstrap.write_inventory` all route through the store API — so the guard passes green on first enable.

---

## Precondition Verification (completed during planning)

The spec's preconditions and review notes require that the read CLI, the driver write surface, AND `skills/migrate-bootstrap/bootstrap.py::write_inventory` all route through the store API before the guard is enabled. A tree audit during planning confirms current compliance:

- **No `sqlite3.connect` outside the inventory module.** The only occurrences are `inventory/db.py:91` (the store's own DB opener, allowlisted) and `tests/test_inventory_db.py:61` (a test, excluded from the scanned source set).
- **The `inventory.db` / `inventory.jsonl` path-name constants** live only inside `engine/inventory/` (`store.py`, `db.py`, `jsonl_io.py`, `record.py`). No skills or non-inventory engine module references them.
- **`bootstrap.write_inventory` does NOT touch the store files directly.** It is pure data assembly: it returns a list of `{id, entity_type, upstreams}` dicts and performs no `open()`/`sqlite3.connect`/JSONL parse. Persistence happens later via the injected `EntityRegistrar`. No migration of the bootstrap writer is required.

**Conclusion:** the precondition holds with zero code migration. The guard can be enabled and will pass on the real tree. Task 1 encodes this audit as the guard's real-tree assertion; Task 2 proves non-vacuity with a synthetic positive control.

---

## File Structure

**Create:**
- `extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py` — the build-failing pytest guard, its allowlist, the real-tree assertion, and the non-vacuous positive/negative controls.

**Reference (read, do not modify):**
- `extensions/data-migration/engine/tests/test_inventory_graph_guard.py` — the source-text grep-guard pattern to mirror (span detection, `line:text` offender format, positive-control test, allows-clean test).
- `extensions/data-migration/engine/tests/test_inventory_path_safety.py` — the source-structure assertion style referenced by the existing guard.
- `extensions/data-migration/engine/inventory/store.py`, `db.py`, `jsonl_io.py` — the allowlisted store-module files (the sole sanctioned accessors).
- `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py:345-366` — `write_inventory`; confirmed to route through plain data + registrar, not the store files.

**Modify:**
- None. (No source migration needed — precondition already satisfied. The guard is additive.)

---

## Context Packets

### Task 1 Context (real-tree guard + allowlist)
- Spec: `.context-index/specs/features/migration-inventory/access-surface-guard.spec.md` (Behavioral Contract; Behaviors 1-3, 5; Acceptance criteria 1-3, 5; Preconditions; Error Cases rows 1-2, 4)
- Charter: `.context-index/specs/features/migration-inventory/charter.md` (capability: "Access-surface guard test"; invariant "Single access surface")
- Source files (full read): `engine/tests/test_inventory_graph_guard.py` (pattern to mirror)
- Source files (signatures/scan targets): all `engine/**/*.py` and `skills/**/*.py` outside `engine/inventory/` and `*/tests/*` — the scanned set
- Allowlist source: `engine/inventory/store.py`, `engine/inventory/db.py`, `engine/inventory/jsonl_io.py`
- Constitution: Principle 3 (single access surface, build-enforced), Principle 6 (fail visibly, file+line)

### Task 2 Context (non-vacuity controls + config error)
- Spec: criteria 4 (deliberate-violation fixture proves the guard fires, excluded from real tree); Error Cases row 3 (allowlist references a non-existent path → config error)
- Source files (full read): `engine/tests/test_inventory_graph_guard.py` (`test_guard_is_not_vacuous_positive_control`, `test_guard_allows_write_inside_chokepoint` style)
- Same scanner module under test from Task 1

### Task 3 Context (CI wiring verification)
- Spec: Behavior "When the guard runs in CI, then a violation blocks the merge"; criterion 5 (runs under pytest and blocks CI)
- Source files: `extensions/data-migration/engine/pyproject.toml` (pytest dev dep + discovery); any CI workflow under `.github/` if present

---

## Parallelization

- Group A (sequential): Task 1 → Task 2 (Task 2's controls call the same scanner function authored in Task 1; same file).
- Group B (independent): Task 3 (CI/discovery verification — no file overlap with the guard test body).

Group B can run in parallel with Group A.

---

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Access-surface scanner + explicit allowlist + real-tree assertion | medium | unit | — | 1 create |
| 2 | Non-vacuity controls (positive/negative fixtures) + allowlist-config error | small | unit | Task 1 | 0 create, 1 modify |
| 3 | CI / pytest discovery verification | small | unit | — | 0 create |

---

## Strategy Assignment

All tasks resolve to the `unit` strategy (source: fallback; no `test_strategy` in spec frontmatter, no `test_strategies` mapping in manifest, no non-unit file-path signals — this is a pure pytest source-text guard). No Strategy Summary or Infrastructure Requirements section is emitted (backward-compatible: all-unit, no `infra_requirements:`).

---

## Task Structure

> Each task follows TDD. The single deliverable is a pytest module mirroring `test_inventory_graph_guard.py`. Because the guard *is* a test, "write failing test, then implement" means: write the scanner-driven assertions (RED — scanner/helpers not yet defined), then implement the scanner helpers and allowlist so they pass (GREEN).

### Task 1: Access-surface scanner + explicit allowlist + real-tree assertion [specialist: none]

**Charter capability:** Access-surface guard test — build-failing check forbidding direct DB/JSONL reads outside the module.
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py` (the guard is itself the test)

**Tests:** `extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py`

**Context to load:**
- `engine/tests/test_inventory_graph_guard.py` (mirror its scanner/offender-format/test shape)
- `engine/inventory/store.py`, `db.py`, `jsonl_io.py` (the allowlist members)

Design notes for the implementer:
- **Forbidden-pattern set** (string-literal detection, mirroring the grep style — no full AST needed): a line is a violation if it contains a direct store access, namely (a) `sqlite3.connect(` on a path involving the DB, or any reference to the `inventory.db` filename literal, or (b) a read/parse of the `inventory.jsonl` filename literal (e.g. `open(... "inventory.jsonl")`, `.read_text()` / `json.loads` over an `inventory.jsonl` path). Detect by the presence of the `"inventory.db"` / `"inventory.jsonl"` filename literals AND a `sqlite3.connect` / `open(` / `read_text` / `json.load` token on the same line, matching the spec's "opening/connecting to the DB path, or reading/parsing the JSONL directly". Keep the matcher conservative and documented so it is actionable, not a blunt substring.
- **Allowlist — enumerated EXPLICITLY** (a literal tuple of file paths, NOT a glob/pattern, per the precondition): `inventory/store.py`, `inventory/db.py`, `inventory/jsonl_io.py`. Resolve each relative to the inventory package dir. The scanner skips files whose resolved path is in this set.
- **Scanned set:** every `*.py` under the engine source root and the skills source root, EXCLUDING (i) the allowlisted store files, (ii) anything under a `tests/` directory (test fixtures intentionally exercise raw access), and (iii) `__pycache__`. Use `Path.rglob("*.py")` from `tests/` parent → engine root, plus the skills tree, mirroring how `test_inventory_graph_guard.py` resolves `GRAPH_PY` via `Path(__file__).resolve().parent.parent`.
- **Offender format:** `relpath:line:text` (extends the existing guard's `line:text` with the file, since this guard is cross-file), so violations are actionable (Principle 6 — fail visibly with file+line).

- [ ] **Write failing test**

```python
# test_inventory_access_surface_guard.py (RED: scanner helpers not yet defined)
def test_real_tree_has_no_out_of_module_store_access():
    offenders = _scan_tree_for_violations()
    assert offenders == [], (
        "direct inventory.db/inventory.jsonl access outside the store module at: "
        + "; ".join(offenders)
    )

def test_allowlist_is_explicit_and_exists():
    # Allowlist is a literal enumeration of existing store-module files.
    for path in _ALLOWLIST:
        assert path.exists(), f"allowlisted store file missing: {path}"
```

- [ ] **Verify test fails**

Run: `python3 -m pytest extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py -q`
Expected: FAIL — `NameError: _scan_tree_for_violations is not defined` (helpers/allowlist not yet implemented).

- [ ] **Implement**

Define `_ALLOWLIST` (explicit tuple of the three store-module `Path`s), `_FORBIDDEN` matcher, `_scan_file(path) -> list[str]`, and `_scan_tree_for_violations() -> list[str]` (walk engine + skills `.py`, skip allowlist + `tests/` + `__pycache__`, aggregate `relpath:line:text`). The real-tree assertion passes because the precondition audit confirmed zero out-of-module access.

- [ ] **Verify test passes**

Run: `python3 -m pytest extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py -q`
Expected: PASS (real tree is clean; allowlist files exist).

- [ ] **Commit**

Branch (if not already created): `feat/migration-inventory/access-surface-guard`

```bash
git add extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py
git commit -m "feat(migration-inventory): add access-surface guard scanner + explicit allowlist"
```

### Task 2: Non-vacuity controls + allowlist-config error [specialist: none]

**Charter capability:** Access-surface guard test (non-vacuity proof; fail-visibly on misconfiguration).
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Modify: `extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py` (append control tests)
- Test: same file

**Tests:** `extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py`

**Context to load:**
- `engine/tests/test_inventory_graph_guard.py` (`test_guard_is_not_vacuous_positive_control` + `test_guard_allows_write_inside_chokepoint` as the model)

Design notes:
- The positive control feeds a **synthetic source string** containing a deliberate out-of-module violation (e.g. `sqlite3.connect(".../inventory.db")` and `open("inventory/inventory.jsonl")`) to the per-source matcher and asserts it is flagged with the correct line(s). This satisfies "deliberate-violation fixture proves the guard fires, EXCLUDED from the real tree" (criterion 4) — the fixture is an in-test string, never a real `.py` file in the scanned tree, so it cannot pollute the real-tree scan.
- The negative control feeds a clean synthetic source (only allowlisted-style access, or no store access) and asserts zero offenders.
- The allowlist-config-error test (Error Cases row 3): when the allowlist enumerates a non-existent path, the guard surfaces a configuration error / assertion failure naming the missing path (fail visibly), not a silent skip. This is covered by `test_allowlist_is_explicit_and_exists` from Task 1 plus an added test that a synthetic non-existent allowlist entry raises/asserts visibly.

- [ ] **Write failing test**

```python
def test_guard_is_not_vacuous_positive_control():
    offending = (
        'def load():\n'
        '    import sqlite3\n'
        '    return sqlite3.connect("inventory/inventory.db")\n'
    )
    offenders = _scan_source("fake/driver.py", offending)
    assert len(offenders) >= 1
    assert "inventory.db" in offenders[0]

def test_guard_allows_clean_source():
    clean = (
        'from inventory.store import InventoryStore\n'
        'def load(root):\n'
        '    return InventoryStore(root).read()\n'
    )
    assert _scan_source("fake/driver.py", clean) == []

def test_allowlist_missing_path_fails_visibly():
    with pytest.raises(AssertionError):
        _assert_allowlist_exists((_INVENTORY_DIR / "does_not_exist.py",))
```

- [ ] **Verify test fails**

Run: `python3 -m pytest extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py -q`
Expected: FAIL — `_scan_source` / `_assert_allowlist_exists` not yet defined (RED), proving the new controls exercise new behavior.

- [ ] **Implement**

Refactor Task 1's per-source logic into a reusable `_scan_source(relpath, src) -> list[str]` (called by both the tree walk and the synthetic controls) and extract `_assert_allowlist_exists(paths)`. Wire `test_real_tree_*` and `_scan_tree_for_violations` onto `_scan_source`.

- [ ] **Verify test passes**

Run: `python3 -m pytest extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py -q`
Expected: PASS — positive control fires, negative control is clean, missing-allowlist-path fails visibly, real tree still green.

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py
git commit -m "feat(migration-inventory): prove access-surface guard non-vacuous + fail-visibly on bad allowlist"
```

### Task 3: CI / pytest discovery verification [specialist: none]

**Charter capability:** Access-surface guard test (runs under pytest/CI so regressions block merge).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: none expected (verification task). If `pyproject.toml` `testpaths` or a CI workflow needs a one-line include to discover the new test, make the minimal edit.

**Tests:** `extensions/data-migration/engine/tests/test_inventory_access_surface_guard.py` (verified discovered by the suite)

**Context to load:**
- `extensions/data-migration/engine/pyproject.toml` (pytest dev dependency + discovery defaults)
- Any `.github/workflows/*.yml` if present (confirm `pytest -q` runs the engine tests)

Design notes:
- The new file lives under `engine/tests/` and matches pytest's default `test_*.py` discovery, identical to `test_inventory_graph_guard.py` — so it is picked up by the same `pytest -q` invocation the constitution declares as the quality gate. This task confirms (via running the full engine suite) that the guard runs as part of the standard run and that a deliberately-injected real-tree violation would fail that run (Behavior: "When the guard runs in CI, then a violation blocks the merge").

- [ ] **Write failing test**

No new test code. The "RED" here is the verification step: temporarily introduce a throwaway violating `.py` under the scanned tree (NOT under `tests/`) and confirm the full-suite `pytest -q` goes red, then remove it.

- [ ] **Verify test fails**

Run (with a temporary out-of-module violator present):
`python3 -m pytest extensions/data-migration/engine -q`
Expected: FAIL — `test_real_tree_has_no_out_of_module_store_access` reports the injected file+line.

- [ ] **Implement**

Remove the temporary violator. If discovery required a `testpaths`/workflow include, apply the minimal edit; otherwise no change.

- [ ] **Verify test passes**

Run: `python3 -m pytest extensions/data-migration/engine -q`
Expected: PASS — full engine suite green, guard included.

- [ ] **Commit**

```bash
git add -A
git commit -m "test(migration-inventory): confirm access-surface guard runs under the standard pytest gate"
```

### Task Ordering

1. Task 1 establishes the scanner, explicit allowlist, and real-tree assertion (foundation).
2. Task 2 proves the guard is non-vacuous and fails visibly on misconfiguration (depends on Task 1's scanner).
3. Task 3 verifies CI/pytest discovery and the merge-blocking behavior (independent of Task 2; can run alongside).

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/engine`, or repo-wide where configured)
- Lint passes: `ruff check .`
- All acceptance criteria from the spec satisfied:
  - Out-of-module `inventory.db` open → guard fails with file+line (Task 1 real-tree assertion + Task 2 positive control).
  - Out-of-module `inventory.jsonl` read/parse → guard fails (Task 2 positive control).
  - Access from the allowlisted store module passes (allowlist exclusion + Task 2 negative control).
  - Deliberate-violation fixture proves non-vacuity, excluded from the real tree (Task 2 synthetic-string controls).
  - Guard runs under pytest and blocks CI on violation (Task 3).
  - Quality gates pass; no constitutional violations.
