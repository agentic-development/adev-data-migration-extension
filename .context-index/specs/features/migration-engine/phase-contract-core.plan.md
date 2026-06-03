<!-- partial_schema: plan@1 -->

# Implementation Plan: Phase-Contract Core — loader, validator, and path-safety

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-engine/charter.md
> **Spec:** .context-index/specs/features/migration-engine/phase-contract-core.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-03)
> **Platform:** adev extension (Claude Code plugin), Python 3.11+ (stdlib-first), pytest

**Goal:** Build the read-only `migration-phases@1` phase-contract loader + validator and the shared path-safety guard that every engine CLI loads through, failing fast with named error codes and shipping a reference contract for the `adev-migrations-eval` fixture.

**Architecture:** The phase-contract core is the single entry point every engine CLI parses its contract through. It lives at the engine root (`extensions/data-migration/engine/`) alongside the already-shipped `backends/` package, mirroring that package's conventions: a `phase_contract_errors.py` named-error-code module (CODE-carrying exception, exit-code 2 convention), pure read-only functions, and stdlib-only parsing. A `pipeline` driver kind is accepted and validated but never expanded here (expansion is `migrate-orchestrate`'s concern); token substitution into `command` argv is the orchestrator's concern (SEC-1) — this loader only checks `command` is a non-empty list of strings. Per the charter's non-negotiable fixture-target contract, the reference `contracts/migration-phases.yaml` for the legacy → dbt+DuckDB fixture must load + validate clean and project the expected `SKILL_BY_PHASE` bindings.

---

## File Structure

**Create:**
- `extensions/data-migration/engine/phase_contract_errors.py` — named error-code constants + `ContractError` (code, message, exit_code=2), bounded-echo helper
- `extensions/data-migration/engine/path_safety.py` — shared path-safety guard: resolve + assert project-root containment; reject `..`, absolute escapes, symlink escapes; open without following final symlink component
- `extensions/data-migration/engine/phase_contract.py` — safe YAML loader (size guard, no alias/anchor/custom-constructor) + normalizer (per-phase `index`) + validator (all rules) + `SKILL_BY_PHASE` projection + `validate` JSON summary
- `extensions/data-migration/contracts/migration-phases.yaml` — reference phase contract for the `adev-migrations-eval` fixture (legacy → dbt+DuckDB)
- `extensions/data-migration/engine/tests/__init__.py` — test package marker
- `extensions/data-migration/engine/tests/test_path_safety.py` — path-safety unit tests
- `extensions/data-migration/engine/tests/test_phase_contract.py` — loader/validator unit tests (valid, every invalid case, JSON summary, SKILL_BY_PHASE)
- `extensions/data-migration/engine/tests/test_reference_contract.py` — fixture-target load+validate+projection test

**Reference (read, do not modify):**
- `extensions/data-migration/engine/backends/errors.py` — Follow this for the error-code module + exception shape (CODE:message render, exit-code 2)
- `extensions/data-migration/engine/backends/__init__.py` — Follow this re-export / package-docstring convention
- `extensions/data-migration/engine/backends/tests/test_types.py` — Follow this pytest layout (`from <module> import ...`, run with rootdir = `engine/`)
- `fixtures/adev-migrations-eval/legacy/config.yaml` — Source shape the reference contract's `ingestion`/`transformation` entity types model
- `fixtures/adev-migrations-eval/dbt_project/models/` — Target dbt models the reference contract's transformation phases lead to

---

## Context Packets

### Task 1 Context (error codes + path-safety guard)
- Spec: `phase-contract-core.spec.md` (Behaviors: path-safety `PATH_ESCAPE`; AC: bounded echo ≤128 chars / never echo `command`)
- Charter: `migration-engine/charter.md` (capability: Path-safety guard; Quality Attributes → Security)
- Constitution: Principle 4 (credentials by name), Principle 6 (fail visibly), "Path safety" coding standard
- Source files (full read): `extensions/data-migration/engine/backends/errors.py` (error-module + exception pattern)
- Reference: `backends/tests/test_types.py` (test layout)

### Task 2 Context (safe YAML loader + normalizer)
- Spec: `phase-contract-core.spec.md` (contract shape §normative; Behaviors: `CONTRACT_TOO_LARGE`, `CONTRACT_PARSE_ERROR`; normalization to per-phase `index`)
- Charter: `migration-engine/charter.md` (capability: Phase-contract loader & validator)
- Constitution: Principle 3 (tooling-agnostic), Coding Standards → "stdlib-first, no heavy dependencies"
- Source files: Task 1's `phase_contract_errors.py` + `path_safety.py` (signatures)

### Task 3 Context (validator + SKILL_BY_PHASE + JSON summary)
- Spec: `phase-contract-core.spec.md` (all Error Cases rows; Behaviors for each named code; `SKILL_BY_PHASE` projection; `validate` JSON summary shape)
- Charter: `migration-engine/charter.md` (capability: Phase-contract loader & validator; Invariant: Total driver resolution; `UNRESOLVED` is runtime-only)
- Constitution: Principle 1 (one driver per `(entity_type,phase)`), Principle 6
- Source files: Task 2's normalizer output shape; Task 1's `phase_contract_errors.py`

### Task 4 Context (reference fixture contract + fixture-target test)
- Spec: `phase-contract-core.spec.md` (AC: fixture-target; Behavior: reference contract validates clean + expected `SKILL_BY_PHASE` bindings)
- Charter: `migration-engine/charter.md` (Quality Attributes → **Fixture-target verification**, non-negotiable; Dependencies → adev-migrations-eval fixture)
- Source files: `fixtures/adev-migrations-eval/legacy/config.yaml`, `fixtures/adev-migrations-eval/dbt_project/models/` (read for entity-type/phase modeling)
- Depends on Tasks 2 + 3 (loader+validator must exist to validate the contract)

## Parallelization

- Group A (sequential): Task 1 → Task 2 → Task 3 (Task 2 imports Task 1's errors+guard; Task 3 validates Task 2's normalized shape)
- Group B (sequential, depends on A): Task 4 (reference contract + fixture-target test needs the finished loader+validator)

All tasks share `phase_contract.py` / its test modules, so the chain is mostly sequential. No independent parallel group exists for this spec.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Error codes + path-safety guard | small | unit | — | 4 create, 0 modify |
| 2 | Safe YAML loader + normalizer | medium | unit | Task 1 | 1 create, 1 modify |
| 3 | Validator + SKILL_BY_PHASE + JSON summary | medium | unit | Task 2 | 0 create, 2 modify |
| 4 | Reference fixture contract + fixture-target test | small | unit | Task 2, Task 3 | 2 create, 0 modify |

> Schema documentation (spec's "Schema doc" task) is satisfied by the normative `migration-phases@1` section already in the spec plus the module docstring authored in Task 2 — no separate doc file is created (avoids a second source of truth for the format).


## Task Structure

> Test invocation note: engine tests run with the rootdir on `sys.path` (mirroring the
> shipped `backends/` package, whose tests import `from backends import ...`). New tests
> import `from phase_contract import ...` / `from path_safety import ...` and are run from
> `extensions/data-migration/engine/` (e.g. `pytest -q tests/`). The constitution quality
> gate is `pytest -q` over the whole repo.

### Task 1: Error codes + path-safety guard [specialist: none]

**Charter capability:** Path-safety guard; Phase-contract loader & validator (shared error surface)
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/engine/phase_contract_errors.py`
- Create: `extensions/data-migration/engine/path_safety.py`
- Create: `extensions/data-migration/engine/tests/__init__.py`
- Create: `extensions/data-migration/engine/tests/test_path_safety.py`
- Test: `extensions/data-migration/engine/tests/test_path_safety.py`

**Tests:** `extensions/data-migration/engine/tests/test_path_safety.py`

**Context to load:**
- `extensions/data-migration/engine/backends/errors.py` (mirror the named-code + `*Error(code, message, exit_code=2)` shape; `CODE:message` `__str__`)
- Spec Behaviors: `PATH_ESCAPE:<path>`; bounded-echo rule (≤128 chars, printable-only, never echo `command`)

- [ ] **Write failing test**

```python
# tests/test_path_safety.py
import os, pytest
from path_safety import safe_resolve, PathEscape

def test_rejects_dotdot_component(tmp_path):
    root = tmp_path
    with pytest.raises(PathEscape) as e:
        safe_resolve(root, "sub/../../etc/passwd")
    assert str(e.value).startswith("PATH_ESCAPE:")

def test_rejects_absolute_outside_root(tmp_path):
    with pytest.raises(PathEscape):
        safe_resolve(tmp_path, "/etc/passwd")

def test_rejects_symlink_escape(tmp_path):
    outside = tmp_path.parent / "outside.txt"; outside.write_text("x")
    link = tmp_path / "link.txt"; os.symlink(outside, link)
    with pytest.raises(PathEscape):
        safe_resolve(tmp_path, "link.txt")

def test_accepts_in_root_descendant(tmp_path):
    f = tmp_path / "ok.txt"; f.write_text("x")
    assert safe_resolve(tmp_path, "ok.txt") == f.resolve()

def test_error_value_is_bounded_and_printable():
    # echoed value capped at 128 chars, non-printables stripped
    from phase_contract_errors import bound_echo
    assert len(bound_echo("a" * 500)) <= 128
    assert "\x00" not in bound_echo("a\x00b")
```

- [ ] **Verify test fails**

Run: `pytest -q tests/test_path_safety.py` (from `extensions/data-migration/engine/`)
Expected: FAIL — `ModuleNotFoundError: No module named 'path_safety'` / `phase_contract_errors`

- [ ] **Implement**

- `phase_contract_errors.py`: named code constants (`UNSUPPORTED_SCHEMA_VERSION`, `NO_ENTITY_TYPES`, `EMPTY_PHASE_LIST`, `DUPLICATE_PHASE_NAME`, `INVALID_PHASE_NAME`, `MISSING_DRIVER`, `INVALID_DRIVER_KIND`, `INVALID_PROBE`, `UNKNOWN_GATE_PHASE`, `MISSING_COMMAND`, `INVALID_ENTITY_TYPE_NAME`, `CONTRACT_TOO_LARGE`, `CONTRACT_PARSE_ERROR`, `PATH_ESCAPE`), a `ContractError(code, message="", exit_code=2)` exception rendering `CODE:message`, and `bound_echo(value)` (≤128 chars, strip non-printables) used everywhere a contract value is surfaced. Never accept/echo a `command` array.
- `path_safety.py`: `PathEscape(ContractError)` with code `PATH_ESCAPE`; `safe_resolve(project_root, candidate)` → realpath under root or raise. Reject `..` components and absolute escapes lexically first, then `os.path.realpath` and assert `commonpath([root_real, resolved]) == root_real`. Provide `safe_open(project_root, candidate)` that opens without following the final symlink component (`os.open` with `O_NOFOLLOW` on the leaf, fd-pinned) — documented single-user TOCTOU acceptance per the spec.

- [ ] **Verify test passes**

Run: `pytest -q tests/test_path_safety.py`
Expected: PASS

- [ ] **Commit**

Branch (if not already created): `feat/migration-engine/phase-contract-core`

```bash
git add extensions/data-migration/engine/phase_contract_errors.py \
        extensions/data-migration/engine/path_safety.py \
        extensions/data-migration/engine/tests/__init__.py \
        extensions/data-migration/engine/tests/test_path_safety.py
git commit -m "feat(migration-engine): add named error codes and path-safety guard"
```

### Task 2: Safe YAML loader + normalizer [specialist: none]

**Charter capability:** Phase-contract loader & validator
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Create: `extensions/data-migration/engine/phase_contract.py`
- Create/Modify: `extensions/data-migration/engine/tests/test_phase_contract.py` (loader/parse/normalize cases)
- Test: `extensions/data-migration/engine/tests/test_phase_contract.py`

**Tests:** `extensions/data-migration/engine/tests/test_phase_contract.py`

**Context to load:**
- Spec §"The `migration-phases@1` contract shape (normative)" + normalization to per-phase zero-based `index`
- Spec Behaviors: `CONTRACT_TOO_LARGE` (size guard default 1 MiB; alias/anchor beyond safe-loader limit), `CONTRACT_PARSE_ERROR:<line>:<col>`
- Constitution: "stdlib-first, no heavy dependencies"; Principle 3 (no vendor terms)
- Task 1's `phase_contract_errors.py` + `path_safety.py`

**Parse-dependency decision [REQUIRES HUMAN APPROVAL]:** The stdlib ships no YAML parser, and PyYAML is not currently installed. The spec mandates a "safe YAML loader (no alias/anchor expansion, no custom constructors)" — the canonical realization is PyYAML's `SafeLoader`. Adding PyYAML as the single declared parse dependency for the engine (pinned, `yaml.load(..., Loader=SafeLoader)`, plus a multi-constructor subclass that raises on anchors/aliases to honor the no-alias-expansion clause) crosses the constitution's "adding a dependency" boundary. The alternative — hand-rolling a minimal YAML subset parser in stdlib — is more code and more risk. **Recommendation: adopt PyYAML SafeLoader as the one engine parse dependency, declared in the engine's packaging.** Confirm before implementing. If declined, fall back to a vendored minimal safe-subset parser (larger task).

- [ ] **Write failing test**

```python
# tests/test_phase_contract.py
import pytest
from phase_contract import load_contract
from phase_contract_errors import ContractError

VALID = """
schema: migration-phases@1
entity_types:
  ingestion_pipeline:
    phases:
      - name: ENUMERATE
        driver: {name: enum, kind: cli, command: ["enum", "{slug}"]}
      - name: LOAD
        probe: {kind: cli, command: ["check", "{slug}"], reached_when: exit_zero}
        driver: {name: load, kind: cli, command: ["load", "{slug}"]}
"""

def test_load_normalizes_phase_index(tmp_path):
    p = tmp_path / "c.yaml"; p.write_text(VALID)
    c = load_contract(tmp_path, p)
    phases = c["entity_types"]["ingestion_pipeline"]["phases"]
    assert [ph["index"] for ph in phases] == [0, 1]
    assert phases[1]["probe"]["reached_when"] == "exit_zero"

def test_oversize_contract_fails_before_materialization(tmp_path):
    p = tmp_path / "big.yaml"; p.write_text("schema: migration-phases@1\n" + "#x\n" * 600000)
    with pytest.raises(ContractError) as e:
        load_contract(tmp_path, p, max_bytes=1 << 20)
    assert e.value.code == "CONTRACT_TOO_LARGE"

def test_malformed_yaml_reports_parse_location(tmp_path):
    p = tmp_path / "bad.yaml"; p.write_text("schema: migration-phases@1\n  : : :\n")
    with pytest.raises(ContractError) as e:
        load_contract(tmp_path, p)
    assert e.value.code == "CONTRACT_PARSE_ERROR"

def test_alias_anchor_rejected(tmp_path):
    p = tmp_path / "anchor.yaml"
    p.write_text("schema: migration-phases@1\nentity_types: &a {}\nx: *a\n")
    with pytest.raises(ContractError):
        load_contract(tmp_path, p)
```

- [ ] **Verify test fails**

Run: `pytest -q tests/test_phase_contract.py`
Expected: FAIL — `No module named 'phase_contract'`

- [ ] **Implement**

`phase_contract.py` with a module docstring documenting the `migration-phases@1` format (the spec's normative section is the source of truth; the docstring cross-references it). `load_contract(project_root, contract_path=None, *, max_bytes=1<<20)`:
1. Resolve the path through `path_safety.safe_resolve` (default `contracts/migration-phases.yaml`).
2. Stat-guard: if size > `max_bytes`, raise `CONTRACT_TOO_LARGE` before reading the body.
3. Parse with a safe loader: PyYAML `SafeLoader` subclass that disallows aliases/anchors (raise `CONTRACT_TOO_LARGE` per spec for alias expansion) and custom constructors; map YAML parse/scan errors to `CONTRACT_PARSE_ERROR:<line>:<col>` using the mark.
4. Normalize: build `{schema, entity_types: {name: {phases: [{name, index, probe?, driver}]}}, dependencies}`, assigning each phase a zero-based `index` from list position. No writes anywhere. (Validation lives in Task 3 and is called by `load_contract` once it exists; this task lands the parse+normalize path and the size/parse error codes.)

- [ ] **Verify test passes**

Run: `pytest -q tests/test_phase_contract.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/phase_contract.py \
        extensions/data-migration/engine/tests/test_phase_contract.py
git commit -m "feat(migration-engine): add safe phase-contract loader and normalizer"
```

### Task 3: Validator + SKILL_BY_PHASE + JSON summary [specialist: none]

**Charter capability:** Phase-contract loader & validator
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Modify: `extensions/data-migration/engine/phase_contract.py` (add `validate_contract`, `skill_by_phase`, `summary`; wire validation into `load_contract`)
- Modify: `extensions/data-migration/engine/tests/test_phase_contract.py` (one case per named error + projection + JSON summary)
- Test: `extensions/data-migration/engine/tests/test_phase_contract.py`

**Tests:** `extensions/data-migration/engine/tests/test_phase_contract.py`

**Context to load:**
- Spec Error Cases table + each named-code Behavior (`UNSUPPORTED_SCHEMA_VERSION`, `NO_ENTITY_TYPES`, `EMPTY_PHASE_LIST`, `DUPLICATE_PHASE_NAME`, `INVALID_PHASE_NAME`, `MISSING_DRIVER`, `INVALID_DRIVER_KIND`, `INVALID_PROBE`, `UNKNOWN_GATE_PHASE`, `MISSING_COMMAND`, `INVALID_ENTITY_TYPE_NAME`)
- Spec: `SKILL_BY_PHASE` = `{(entity_type, phase): {name, kind, command}}`; `validate` JSON summary `{schema, entity_types:[{name, phase_count}], driver_kinds:{<kind>:<count>}, ok:true}`
- Charter Invariant: `UNRESOLVED` is a runtime resolution outcome, NEVER a legal contract `driver.kind`
- Task 1's `phase_contract_errors.py`

- [ ] **Write failing test**

```python
def test_skill_by_phase_projection(tmp_path):
    p = tmp_path / "c.yaml"; p.write_text(VALID)
    c = load_contract(tmp_path, p)
    sbp = skill_by_phase(c)
    assert sbp[("ingestion_pipeline", "LOAD")] == {"name": "load", "kind": "cli", "command": ["load", "{slug}"]}

@pytest.mark.parametrize("yaml_text, code", [
    ("schema: nope\nentity_types: {x: {}}\n", "UNSUPPORTED_SCHEMA_VERSION"),
    ("schema: migration-phases@1\nentity_types: {}\n", "NO_ENTITY_TYPES"),
    ("schema: migration-phases@1\nentity_types: {ingestion_pipeline: {phases: []}}\n", "EMPTY_PHASE_LIST"),
    # duplicate phase, bad phase name, missing driver, bad driver kind,
    # bad probe, unknown gate phase, missing command, bad entity-type name ...
])
def test_invalid_cases_named_code(tmp_path, yaml_text, code):
    p = tmp_path / "c.yaml"; p.write_text(yaml_text)
    with pytest.raises(ContractError) as e:
        load_contract(tmp_path, p)
    assert e.value.code == code

def test_validate_summary_shape(tmp_path):
    p = tmp_path / "c.yaml"; p.write_text(VALID)
    s = summary(load_contract(tmp_path, p))
    assert s["ok"] is True and s["schema"] == "migration-phases@1"
    assert {"name": "ingestion_pipeline", "phase_count": 2} in s["entity_types"]
    assert s["driver_kinds"]["cli"] == 2

def test_unresolved_is_not_a_legal_driver_kind(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(VALID.replace("kind: cli, command", "kind: UNRESOLVED, command", 1))
    with pytest.raises(ContractError) as e:
        load_contract(tmp_path, p)
    assert e.value.code == "INVALID_DRIVER_KIND"
```

- [ ] **Verify test fails**

Run: `pytest -q tests/test_phase_contract.py`
Expected: FAIL — `validate_contract`/`skill_by_phase`/`summary` undefined; invalid contracts currently load

- [ ] **Implement**

Add to `phase_contract.py`:
- `validate_contract(normalized)` enforcing every rule in the spec's Error Cases table in deterministic order, each raising `ContractError(<CODE>:<bounded location>)` and writing nothing. Phase-name regex `^[A-Z][A-Z0-9_]*$`; entity-type regex `^[a-z][a-z0-9_]*$`; `driver.kind ∈ {cli, specialist, skill, pipeline}` (a `pipeline` kind is accepted/validated, never expanded here); `probe.kind ∈ {cli, none}`, `probe.reached_when ∈ {exit_zero, stdout_json_true}`; every declared `command` (driver and probe) a non-empty list of strings else `MISSING_COMMAND:<et>:<phase>:<driver|probe>`; `dependencies.default_required_upstream_phase` must name a phase present in some entity type.
- Wire `validate_contract` into `load_contract` after normalization so loading a bad contract fails fast.
- `skill_by_phase(normalized)` → `{(entity_type, phase): {name, kind, command}}` (full driver object).
- `summary(normalized)` → `{schema, entity_types:[{name, phase_count}], driver_kinds:{<kind>:<count>}, ok: True}`; bound any echoed value via `bound_echo`; never include `command` contents in the summary.

- [ ] **Verify test passes**

Run: `pytest -q tests/test_phase_contract.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/phase_contract.py \
        extensions/data-migration/engine/tests/test_phase_contract.py
git commit -m "feat(migration-engine): add contract validator, SKILL_BY_PHASE projection, and JSON summary"
```

### Task 4: Reference fixture contract + fixture-target test [specialist: none]

**Charter capability:** Phase-contract loader & validator (fixture-target verification — charter-level non-negotiable)
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2, Task 3
**Files:**
- Create: `extensions/data-migration/contracts/migration-phases.yaml`
- Create: `extensions/data-migration/engine/tests/test_reference_contract.py`
- Test: `extensions/data-migration/engine/tests/test_reference_contract.py`

**Tests:** `extensions/data-migration/engine/tests/test_reference_contract.py`

**Context to load:**
- Charter Quality Attributes → **Fixture-target verification** (every spec MUST check against `fixtures/adev-migrations-eval`)
- `fixtures/adev-migrations-eval/legacy/config.yaml` (sources/joins → ingestion + transformation entity types)
- `fixtures/adev-migrations-eval/dbt_project/models/{staging,marts}/` (target dbt models the transformation phases produce)
- Spec Behavior: reference contract validates clean + `SKILL_BY_PHASE` contains expected `(entity_type, phase)` bindings

- [ ] **Write failing test**

```python
# tests/test_reference_contract.py
from pathlib import Path
from phase_contract import load_contract, skill_by_phase, summary

REPO_ROOT = Path(__file__).resolve().parents[4]   # -> repo root
CONTRACT = REPO_ROOT / "extensions/data-migration/contracts/migration-phases.yaml"
EXT_ROOT = REPO_ROOT / "extensions/data-migration"

def test_reference_contract_validates_clean():
    c = load_contract(EXT_ROOT, CONTRACT)        # no raise == clean
    assert summary(c)["ok"] is True

def test_reference_contract_expected_bindings():
    sbp = skill_by_phase(load_contract(EXT_ROOT, CONTRACT))
    # legacy -> dbt+DuckDB: an ingestion entity type and a transformation entity type
    keys = set(sbp.keys())
    assert any(et == "ingestion_pipeline" for et, _ in keys)
    assert any(et == "transformation_pipeline" for et, _ in keys)
    # every bound driver has a vendor-neutral kind
    assert all(v["kind"] in {"cli", "specialist", "skill", "pipeline"} for v in sbp.values())
```

- [ ] **Verify test fails**

Run: `pytest -q tests/test_reference_contract.py`
Expected: FAIL — `contracts/migration-phases.yaml` does not exist

- [ ] **Implement**

Author `extensions/data-migration/contracts/migration-phases.yaml` (`schema: migration-phases@1`) modeling the fixture's legacy → dbt+DuckDB migration with two entity types (e.g. `ingestion_pipeline`, `transformation_pipeline`), each with an ordered UPPER_SNAKE phase enum, optional per-phase `probe` (`kind: cli`), and a required vendor-neutral `driver` per phase (`kind ∈ {cli, skill, pipeline}`, `command` argv with `{slug}`/`{entity}` tokens). Keep it free of any source-system/cloud/target-framework literal in field *names* (dbt/DuckDB may appear only inside example `command` argv values authored for the fixture, never as schema concepts) — Principle 3. Confirm it loads + validates clean via the loader.

- [ ] **Verify test passes**

Run: `pytest -q tests/test_reference_contract.py` and full `pytest -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/contracts/migration-phases.yaml \
        extensions/data-migration/engine/tests/test_reference_contract.py
git commit -m "feat(migration-engine): add adev-migrations-eval reference phase contract and fixture-target test"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (engine tests run with rootdir = `extensions/data-migration/engine/`)
- Lint passes: `ruff check .`
- All acceptance criteria from `phase-contract-core.spec.md` satisfied:
  - `migration-phases@1` documented (spec normative section + Task 2 module docstring)
  - Loader returns normalized object with per-phase `index`, performs no writes
  - `SKILL_BY_PHASE` projects `{(entity_type, phase): {name, kind, command}}`
  - Safe YAML loader behind size guard (`CONTRACT_TOO_LARGE`)
  - Bounded echo (≤128 chars, printable-only); `command` contents never echoed
  - Every error case emits its exact named code on stderr, exit 2, writes nothing
  - Path-safety guard rejects `..`, absolute escapes, symlink escapes with `PATH_ESCAPE:<path>` before any read
  - `validate` emits the structured JSON summary on success
  - Fixture-target: reference `migration-phases.yaml` loads + validates clean with expected bindings
- No constitutional violations (Principles 1, 3, 4, 6)

> Open item carried for human approval before `/adev:implement`: the **parse-dependency decision** in Task 2 (adopt PyYAML `SafeLoader` as the single declared engine parse dependency vs. vendor a minimal safe-subset parser). PyYAML is not currently installed and adding a dependency crosses a constitutional boundary.
