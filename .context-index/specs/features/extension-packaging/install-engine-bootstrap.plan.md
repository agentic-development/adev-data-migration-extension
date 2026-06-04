# Implementation Plan: install-engine.sh Bootstrap + Install Docs

> **Methodology:** adev
> **Charter:** .context-index/specs/features/extension-packaging/charter.md
> **Spec:** .context-index/specs/features/extension-packaging/install-engine-bootstrap.spec.md
> **Review:** PASS (2026-06-03)
> **Platform:** adev extension (Claude Code plugin), Bash + Python 3.11+ engine, test runners pytest / node:test

**Goal:** Build `extensions/data-migration/bin/install-engine.sh` — the idempotent, path-safe out-of-band bootstrap that copies the Python state-machine engine, the skills' helper scripts, and the `migration-phases.yaml` contract template into a consumer's `.context-index/scripts/` — plus the two-step install / bootstrap / extension-points documentation.

**Architecture:** The bootstrap closes the gap left by `adev extension install`, whose `provides.*` channels carry no arbitrary-script payload (only SKILL.md, recognized domain files, governance entries, samples). It is a stdlib-`bash` script (`set -euo pipefail`) that validates its consumer-root argument is project-root-contained (rejecting `..`, absolute escapes, symlink escapes — mirroring the engine's `path_safety.py` containment logic in bash, since the bootstrap runs before any Python is present in the consumer), fails fast with named error codes (`MISSING_ARG`, `NO_CONTEXT_INDEX`, `ENGINE_SOURCE_MISSING`, `PATH_ESCAPE`), and copies engine-owned files idempotently (refresh-in-place, no clobber of consumer files outside the engine dir, no duplication). Tests invoke the script via `subprocess` from pytest, including the charter-mandated fixture-target verification against `fixtures/adev-migrations-eval`.

---

## File Structure

**Create:**
- `extensions/data-migration/bin/install-engine.sh` — the bootstrap script (the deliverable).
- `extensions/data-migration/tests/test_install_engine.py` — pytest suite invoking the script via subprocess (arg validation, copy, idempotency, path-escape, fixture-target).
- `extensions/data-migration/README.md` — two-step install contract + extension-points guide + worked example (or `docs/INSTALL.md`; README chosen to match the orientation's intended layout).

**Modify:**
- `.context-index/specs/features/extension-packaging/charter.md:83` — flip the `bin/install-engine.sh bootstrap` capability Status to `planned` (Execution Handoff post-step).

**Reference (read, do not modify):**
- `extensions/data-migration/engine/path_safety.py` — containment logic to mirror in bash (`..` rejection, `realpath` + `commonpath` equality).
- `extensions/data-migration/engine/tests/test_lifecycle_fixture_target.py` — established fixture-target test pattern (REPO_ROOT resolution, real-contract round-trip).
- `extensions/data-migration/tests/test_extension_manifest.py` — subprocess + tmp-consumer test pattern, engine-absence assertions.
- `extensions/data-migration/adev-extension.yaml` — documents what `provides.*` delivers vs. what the bootstrap must deliver (the seam this plan implements).
- `extensions/data-migration/contracts/migration-phases.yaml` — the contract template the script copies.
- `.context-index/orientation/architecture.md` — intended extension layout + install-channel constraint.

## Context Packets

### Task 1 Context (bootstrap script — core copy + arg/context validation)
- Spec: `install-engine-bootstrap.spec.md` (criteria 1, behaviors 1 & 3; error cases `MISSING_ARG`, `NO_CONTEXT_INDEX`, `ENGINE_SOURCE_MISSING`)
- Charter: `charter.md` (capability: `bin/install-engine.sh` bootstrap; invariant "Honor the install-channel constraint")
- Source files: `engine/path_safety.py` (full read — bash mirrors its containment intent), `adev-extension.yaml` (provides.* exclusion comments), `.context-index/orientation/architecture.md` (engine delivered to `.context-index/scripts/`)
- Reference layout: engine dir = `extensions/data-migration/engine/`, helpers = `skills/migrate-bootstrap/bootstrap.py` + `skills/migrate-orchestrate/orchestrate.py`, contract = `contracts/migration-phases.yaml`

### Task 2 Context (path-safety guard in bash)
- Spec: criterion 2; behavior 2; error case `PATH_ESCAPE` (non-zero)
- Source files: `engine/path_safety.py` (`safe_resolve`: `..` rejection, `realpath`, `commonpath` equality), `engine/tests/test_path_safety.py` (rejection cases to mirror)
- Constitution: "Path safety" coding standard — reject `..`, absolute escapes, unresolved symlinks before any copy

### Task 3 Context (idempotency)
- Spec: criterion 3; behavior 3; postcondition "no-op diff for engine files, never alters consumer-owned files"
- Source files: Task 1's `install-engine.sh` (the copy logic being made idempotent)

### Task 4 Context (tests incl. fixture-target)
- Spec: criteria 1-3 & 5 (fixture-target); all error cases
- Charter: Quality Attributes — "Fixture-target verification (charter-level, inherited by ALL specs)"
- Source files: `engine/tests/test_lifecycle_fixture_target.py` (REPO_ROOT pattern), `tests/test_extension_manifest.py` (subprocess + tmp-consumer pattern)
- Fixture: `fixtures/adev-migrations-eval/` (target consumer; has no `.context-index/` yet — test must scaffold a minimal one in tmp or copy the fixture into tmp)

### Task 5 Context (install + extension-points docs + worked example)
- Spec: criterion 4; behavior 4; the doc-completeness quality attribute
- Charter: "two-step install contract + docs", "Worked example" capabilities; Scope (in/out)
- Source files: `adev-extension.yaml` (provides.* channels to describe), `.context-index/orientation/architecture.md` (extension-points list), `contracts/migration-phases.yaml` (`SKILL_BY_PHASE` drivers a consumer supplies)
- Constitution: "Credentials by name only" (Principle 4) — any driver-config example uses env-var names only

## Parallelization

- Group A (sequential): Task 1 → Task 2 → Task 3 (all edit `bin/install-engine.sh`; shared file, must be sequential)
- Group B (sequential, depends on A): Task 4 (tests, exercises the finished script)
- Group C (independent): Task 5 (docs — no overlap with the script or tests)

Group C can run in parallel with Groups A/B. Group B starts after Group A completes.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Bootstrap copy + arg/context/source validation | medium | unit | — | 1 create |
| 2 | Path-safety guard in bash (PATH_ESCAPE) | small | unit | Task 1 | 0 create, 1 modify |
| 3 | Idempotent engine-owned copy | small | unit | Task 2 | 0 create, 1 modify |
| 4 | Tests incl. fixture-target verification | medium | unit | Task 3 | 1 create |
| 5 | Install / bootstrap / extension-points docs + worked example | medium | unit | — | 1 create |

## Task Structure

### Task 1: Bootstrap copy + arg/context/source validation [specialist: none]

**Charter capability:** `bin/install-engine.sh` bootstrap — idempotent, path-safe copy of engine + phase-contract template into a consumer.
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/bin/install-engine.sh`
- Create: `extensions/data-migration/tests/test_install_engine.py` (this task creates the file with its first failing tests; Tasks 2-5 extend it)

**Tests:** `extensions/data-migration/tests/test_install_engine.py` — subprocess-invokes the script.

**Context to load:**
- `engine/path_safety.py` (intent to mirror)
- `adev-extension.yaml` (the provides.* exclusion this closes)
- `.context-index/orientation/architecture.md` (target = consumer `.context-index/scripts/`)

- [ ] **Write failing test**

```python
import subprocess, shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "extensions/data-migration/bin/install-engine.sh"

def _make_consumer(tmp_path):
    root = tmp_path / "consumer"
    (root / ".context-index").mkdir(parents=True)
    return root

def test_copies_engine_helpers_and_contract(tmp_path):
    consumer = _make_consumer(tmp_path)
    res = subprocess.run(["bash", str(SCRIPT), str(consumer)],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    scripts = consumer / ".context-index" / "scripts"
    # engine landed and is runnable (a representative CLI present)
    assert (scripts / "engine" / "next_action.py").exists()
    # skills' helper scripts landed
    assert (scripts / "skills" / "migrate-bootstrap" / "bootstrap.py").exists()
    assert (scripts / "skills" / "migrate-orchestrate" / "orchestrate.py").exists()
    # phase-contract template landed
    assert (scripts / "contracts" / "migration-phases.yaml").exists()

def test_missing_arg_rejected(tmp_path):
    res = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True)
    assert res.returncode != 0
    assert "MISSING_ARG" in res.stderr

def test_no_context_index_rejected(tmp_path):
    bare = tmp_path / "bare"; bare.mkdir()
    res = subprocess.run(["bash", str(SCRIPT), str(bare)], capture_output=True, text=True)
    assert res.returncode != 0
    assert "NO_CONTEXT_INDEX" in res.stderr
```

- [ ] **Verify test fails**

Run: `cd extensions/data-migration && pytest -q tests/test_install_engine.py`
Expected: FAIL — script does not exist / copies nothing.

- [ ] **Implement**

Author `bin/install-engine.sh`:
- `#!/usr/bin/env bash` + `set -euo pipefail`.
- Resolve `EXT_ROOT` from the script's own location (`$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)`) so engine sources are found regardless of caller cwd.
- `MISSING_ARG`: if `$#` < 1 or `$1` empty → print `MISSING_ARG: consumer-root required` to stderr, exit non-zero — before any path resolution.
- `NO_CONTEXT_INDEX`: if `<consumer-root>/.context-index` absent → print `NO_CONTEXT_INDEX: run adev:init / adev extension install first`, exit non-zero.
- `ENGINE_SOURCE_MISSING`: if `$EXT_ROOT/engine`, the helper scripts, or `contracts/migration-phases.yaml` are absent in the extension tree → print `ENGINE_SOURCE_MISSING`, exit non-zero (fail fast).
- Copy `engine/` (excluding caches: `__pycache__`, `.pytest_cache`, `.ruff_cache`), `skills/migrate-bootstrap/bootstrap.py`, `skills/migrate-orchestrate/orchestrate.py`, and `contracts/migration-phases.yaml` into `<consumer-root>/.context-index/scripts/{engine,skills/...,contracts}/`.
- Emit a structured JSON summary on stdout (constitution CLI convention) listing copied roots and the resolved target.
- Path-safety guard is added in Task 2; idempotency hardening in Task 3.

- [ ] **Verify test passes**

Run: `cd extensions/data-migration && pytest -q tests/test_install_engine.py`
Expected: PASS

- [ ] **Commit**

Branch (if not already created): `feat/extension-packaging/install-engine-bootstrap`

```bash
git add extensions/data-migration/bin/install-engine.sh extensions/data-migration/tests/test_install_engine.py
git commit -m "feat(extension-packaging): add install-engine.sh engine bootstrap copy"
```

### Task 2: Path-safety guard in bash (PATH_ESCAPE) [specialist: none]

**Depends on:** Task 1
**Charter capability:** `bin/install-engine.sh` bootstrap (path-safety invariant).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/bin/install-engine.sh`
- Test: `extensions/data-migration/tests/test_install_engine.py`

**Tests:** `extensions/data-migration/tests/test_install_engine.py`

**Context to load:**
- `engine/path_safety.py` (`safe_resolve`: lexical `..` rejection, `realpath`, `commonpath` equality)

- [ ] **Write failing test**

```python
def test_dotdot_component_rejected(tmp_path):
    consumer = _make_consumer(tmp_path)
    bad = str(consumer) + "/../escape"
    res = subprocess.run(["bash", str(SCRIPT), bad], capture_output=True, text=True)
    assert res.returncode != 0
    assert "PATH_ESCAPE" in res.stderr
    # nothing copied
    assert not (consumer / ".context-index" / "scripts").exists()

def test_symlink_escape_rejected(tmp_path):
    outside = tmp_path / "outside"; (outside / ".context-index").mkdir(parents=True)
    link = tmp_path / "linked"
    link.symlink_to(outside)  # leaf symlink whose real target is a sibling
    # The guard resolves realpath under the declared base; an escaping symlink
    # target outside the resolved consumer root is rejected before copy.
    res = subprocess.run(["bash", str(SCRIPT), str(link / "..")],
                         capture_output=True, text=True)
    assert res.returncode != 0
    assert "PATH_ESCAPE" in res.stderr
```

- [ ] **Verify test fails**

Run: `cd extensions/data-migration && pytest -q tests/test_install_engine.py -k path or escape or dotdot or symlink`
Expected: FAIL — guard not yet present; `..` arg is accepted or copy proceeds.

- [ ] **Implement**

In `install-engine.sh`, before any copy:
- Reject any argument containing a `..` path component lexically (mirror `safe_resolve`'s lexical screen) → `PATH_ESCAPE`, non-zero exit.
- `realpath` the consumer root; assert the resolved real path does not traverse outside an intended base (mirror the `commonpath`-equality containment: the resolved target's `.context-index/scripts` parent must remain under the resolved consumer root, not a symlink-redirected location). On any escape → print `PATH_ESCAPE: <bounded path>` to stderr, exit non-zero, copy nothing.
- Perform the guard strictly before the copy block so no partial write precedes a rejection.

- [ ] **Verify test passes**

Run: `cd extensions/data-migration && pytest -q tests/test_install_engine.py`
Expected: PASS (existing Task-1 tests stay green).

- [ ] **Commit**

```bash
git add extensions/data-migration/bin/install-engine.sh extensions/data-migration/tests/test_install_engine.py
git commit -m "feat(extension-packaging): reject path escapes in install-engine.sh (PATH_ESCAPE)"
```

### Task 3: Idempotent engine-owned copy [specialist: none]

**Depends on:** Task 2
**Charter capability:** `bin/install-engine.sh` bootstrap (idempotency invariant).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/bin/install-engine.sh`
- Test: `extensions/data-migration/tests/test_install_engine.py`

**Tests:** `extensions/data-migration/tests/test_install_engine.py`

**Context to load:**
- Task 1's copy block (the logic being made idempotent)

- [ ] **Write failing test**

```python
def test_rerun_is_noop_and_preserves_consumer_files(tmp_path):
    consumer = _make_consumer(tmp_path)
    # a consumer-owned file OUTSIDE the engine dir must never be touched
    user_file = consumer / ".context-index" / "scripts" / "my-custom.py"
    user_file.parent.mkdir(parents=True, exist_ok=True)
    user_file.write_text("# consumer code\n")

    assert subprocess.run(["bash", str(SCRIPT), str(consumer)]).returncode == 0
    first = (consumer / ".context-index" / "scripts" / "engine" / "next_action.py").read_bytes()
    assert subprocess.run(["bash", str(SCRIPT), str(consumer)]).returncode == 0
    second = (consumer / ".context-index" / "scripts" / "engine" / "next_action.py").read_bytes()
    assert first == second                      # engine files refreshed, no duplication
    assert user_file.read_text() == "# consumer code\n"   # consumer file untouched
```

- [ ] **Verify test fails**

Run: `cd extensions/data-migration && pytest -q tests/test_install_engine.py -k rerun or noop or idempot`
Expected: FAIL if the first cut duplicated/clobbered (or PASS already — if so, harden with an explicit deterministic-copy assertion so idempotency is contract-tested, not incidental).

- [ ] **Implement**

In `install-engine.sh`, make the copy idempotent:
- Refresh only engine-owned destinations (`scripts/engine`, `scripts/skills/migrate-*`, `scripts/contracts/migration-phases.yaml`) — e.g. remove-then-recopy each engine-owned root, or `cp` with overwrite, so a re-run is a no-op diff.
- Never recursively delete or rewrite `scripts/` wholesale — consumer files alongside the engine (e.g. `my-custom.py`) stay byte-unchanged.
- Exclude `__pycache__`/cache dirs from the copy so re-runs don't drift on transient bytes.

- [ ] **Verify test passes**

Run: `cd extensions/data-migration && pytest -q tests/test_install_engine.py`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/bin/install-engine.sh extensions/data-migration/tests/test_install_engine.py
git commit -m "feat(extension-packaging): make install-engine.sh idempotent (engine-owned refresh)"
```

### Task 4: Tests incl. fixture-target verification [specialist: none]

**Depends on:** Task 3
**Charter capability:** Fixture-target verification (charter-level, inherited by all specs).
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create/extend: `extensions/data-migration/tests/test_install_engine.py`

**Tests:** `extensions/data-migration/tests/test_install_engine.py`

**Context to load:**
- `engine/tests/test_lifecycle_fixture_target.py` (REPO_ROOT + real-contract pattern)
- `tests/test_extension_manifest.py` (subprocess + tmp-consumer pattern)
- `fixtures/adev-migrations-eval/` (the fixture; it has no `.context-index/` — the test scaffolds one in a tmp copy)

- [ ] **Write failing test**

```python
def test_fixture_target_bootstrap_and_noop_rerun(tmp_path):
    # CHARTER-MANDATED fixture-target: bootstrap into a tmp copy of the eval fixture
    # (post `adev extension install` is simulated by creating .context-index/).
    fixture_src = REPO_ROOT / "fixtures" / "adev-migrations-eval"
    consumer = tmp_path / "adev-migrations-eval"
    shutil.copytree(fixture_src, consumer)
    (consumer / ".context-index").mkdir(exist_ok=True)

    assert subprocess.run(["bash", str(SCRIPT), str(consumer)],
                          capture_output=True, text=True).returncode == 0
    scripts = consumer / ".context-index" / "scripts"
    # runnable engine present in the fixture
    assert (scripts / "engine" / "next_action.py").exists()
    assert (scripts / "contracts" / "migration-phases.yaml").exists()

    # re-run is a no-op diff over engine files
    before = (scripts / "engine" / "next_action.py").read_bytes()
    assert subprocess.run(["bash", str(SCRIPT), str(consumer)]).returncode == 0
    assert (scripts / "engine" / "next_action.py").read_bytes() == before

def test_engine_source_missing_fails_fast(tmp_path):
    # copy the bin/ script into an isolated tree WITHOUT engine sources → ENGINE_SOURCE_MISSING
    fake_ext = tmp_path / "ext" / "bin"; fake_ext.mkdir(parents=True)
    shutil.copy(SCRIPT, fake_ext / "install-engine.sh")
    consumer = _make_consumer(tmp_path)
    res = subprocess.run(["bash", str(fake_ext / "install-engine.sh"), str(consumer)],
                         capture_output=True, text=True)
    assert res.returncode != 0
    assert "ENGINE_SOURCE_MISSING" in res.stderr
```

- [ ] **Verify test fails**

Run: `cd extensions/data-migration && pytest -q tests/test_install_engine.py -k fixture or engine_source`
Expected: FAIL until the script's fail-fast + fixture round-trip both hold.

- [ ] **Implement**

- Consolidate all error-case + happy-path tests into `tests/test_install_engine.py`; ensure each spec error code (`MISSING_ARG`, `NO_CONTEXT_INDEX`, `ENGINE_SOURCE_MISSING`, `PATH_ESCAPE`) has a dedicated assertion.
- Fill any script gaps surfaced by the fixture-target test (e.g. the runnable-engine check `python next_action.py --help` exiting cleanly, if added).

- [ ] **Verify test passes**

Run: `cd extensions/data-migration && pytest -q`
Expected: PASS (full suite, including pre-existing tests)

- [ ] **Commit**

```bash
git add extensions/data-migration/tests/test_install_engine.py extensions/data-migration/bin/install-engine.sh
git commit -m "test(extension-packaging): fixture-target + error-code coverage for install-engine.sh"
```

### Task 5: Install / bootstrap / extension-points docs + worked example [specialist: none]

**Charter capability:** Two-step install contract + docs; Worked example.
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/README.md`

**Tests:** `extensions/data-migration/tests/test_install_engine.py` — add a lightweight doc-presence assertion (the two-step contract section + the four extension-point names are present in README.md) so the docs are contract-checked, not free-form.

**Context to load:**
- `adev-extension.yaml` (provides.* channels)
- `.context-index/orientation/architecture.md` (extension-points list + install-channel constraint)
- `contracts/migration-phases.yaml` (`SKILL_BY_PHASE` drivers a consumer supplies)
- Constitution Principle 4 — "Credentials by name only" for any driver-config example.

- [ ] **Write failing test**

```python
def test_readme_documents_two_step_and_extension_points():
    readme = (REPO_ROOT / "extensions/data-migration/README.md").read_text()
    assert "adev extension install" in readme
    assert "install-engine.sh" in readme
    for point in ("source-enumeration", "lineage", "artifact-generation", "CI", "probe"):
        assert point in readme.lower() or point in readme
    # credentials by name only — no inlined secret-looking literals
    assert "Bearer " not in readme
```

- [ ] **Verify test fails**

Run: `cd extensions/data-migration && pytest -q tests/test_install_engine.py -k readme`
Expected: FAIL — README.md does not exist.

- [ ] **Implement**

Author `extensions/data-migration/README.md`:
- **Two-step install contract:** (1) `adev extension install <path>` (delivers skills + domain-profile + governance + samples via `provides.*`); (2) `bash extensions/data-migration/bin/install-engine.sh <consumer-root>` (delivers the engine + helper scripts + phase-contract template into `<consumer-root>/.context-index/scripts/`). Explain WHY two steps (the install-channel constraint — no script payload channel).
- **Extension points a consumer supplies:** the drivers named in `SKILL_BY_PHASE` — source-enumeration, lineage, artifact-generation, CI gating, phase-probe drivers. State the engine resolves but never implements them.
- **Driver-config example:** show credentials by **environment-variable name only** (e.g. `SOURCE_API_TOKEN`), never an inlined token/cookie/bearer value (Principle 4).
- **Worked example:** install + bootstrap + run against the `adev-migrations-eval` fixture; point to `fixtures/adev-migrations-eval/`.
- No AI-attribution content (Principle 5); the install path references credentials by name (Principle 4).

- [ ] **Verify test passes**

Run: `cd extensions/data-migration && pytest -q tests/test_install_engine.py -k readme`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/README.md extensions/data-migration/tests/test_install_engine.py
git commit -m "docs(extension-packaging): two-step install + extension-points guide + worked example"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `cd extensions/data-migration && pytest -q`
- Lint passes: `ruff check .`
- Script lints clean (advisory): `shellcheck extensions/data-migration/bin/install-engine.sh` if `shellcheck` is available
- All acceptance criteria from the spec satisfied (criteria 1-6), including the charter-mandated fixture-target verification.
