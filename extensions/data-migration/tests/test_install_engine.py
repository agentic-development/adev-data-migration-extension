"""Tests for extensions/data-migration/bin/install-engine.sh.

The out-of-band bootstrap that copies the Python state-machine engine, the
skills' helper scripts (bootstrap.py / orchestrate.py), and the
contracts/migration-phases.yaml template into a consumer's
``.context-index/scripts/`` — the half of the two-step install contract that
``adev extension install`` has no channel for.

Each test shells the script out via ``subprocess`` (it is a bash deliverable,
not a Python module). Coverage:

* arg / context / engine-source validation error codes
  (MISSING_ARG, NO_CONTEXT_INDEX, ENGINE_SOURCE_MISSING);
* path-escape rejection (PATH_ESCAPE) for ``..`` components and symlink escapes;
* idempotent re-run (engine-owned refresh, consumer files untouched);
* charter-mandated fixture-target round-trip against adev-migrations-eval;
* README doc-presence contract.
"""

import subprocess
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "extensions/data-migration/bin/install-engine.sh"


def _make_consumer(tmp_path):
    root = tmp_path / "consumer"
    (root / ".context-index").mkdir(parents=True)
    return root


# ── Task 1: copy + arg/context/source validation ───────────────────────────
def test_copies_engine_helpers_and_contract(tmp_path):
    consumer = _make_consumer(tmp_path)
    res = subprocess.run(["bash", str(SCRIPT), str(consumer)],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    scripts = consumer / ".context-index" / "scripts"
    # engine landed and is runnable (a representative CLI present)
    assert (scripts / "engine" / "next_action.py").exists()
    # skills' helper scripts landed (incl. the bootstrap-config CLI / driver wiring)
    assert (scripts / "skills" / "migrate-bootstrap" / "bootstrap.py").exists()
    assert (scripts / "skills" / "migrate-bootstrap" / "bootstrap_cli.py").exists()
    assert (scripts / "skills" / "migrate-orchestrate" / "orchestrate.py").exists()
    # phase-contract template landed
    assert (scripts / "contracts" / "migration-phases.yaml").exists()
    # the inventory store package + its read/write CLIs landed (inside the engine tree)
    assert (scripts / "engine" / "inventory" / "store.py").exists()
    assert (scripts / "engine" / "bin" / "inventory_query.py").exists()
    assert (scripts / "engine" / "bin" / "inventory_write.py").exists()
    # the derived inventory index is gitignored in the consumer
    gitignore = (consumer / ".gitignore").read_text()
    assert "inventory/inventory.db" in gitignore
    assert "inventory/inventory.db-wal" in gitignore
    assert "inventory/inventory.db-shm" in gitignore


def test_inventory_gitignore_is_idempotent(tmp_path):
    consumer = _make_consumer(tmp_path)
    assert subprocess.run(["bash", str(SCRIPT), str(consumer)]).returncode == 0
    assert subprocess.run(["bash", str(SCRIPT), str(consumer)]).returncode == 0
    gitignore = (consumer / ".gitignore").read_text()
    # the ignore block is appended exactly once across re-runs (marker not duplicated)
    assert gitignore.count("inventory derived index") == 1
    assert gitignore.count("inventory/inventory.db\n") == 1


def test_inventory_gitignore_preserves_existing_entries(tmp_path):
    consumer = _make_consumer(tmp_path)
    (consumer / ".gitignore").write_text("*.log\n/build/\n")
    assert subprocess.run(["bash", str(SCRIPT), str(consumer)]).returncode == 0
    gitignore = (consumer / ".gitignore").read_text()
    # pre-existing consumer entries survive; the inventory block is appended
    assert "*.log" in gitignore and "/build/" in gitignore
    assert "inventory/inventory.db" in gitignore


def test_missing_arg_rejected(tmp_path):
    res = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True)
    assert res.returncode != 0
    assert "MISSING_ARG" in res.stderr


def test_no_context_index_rejected(tmp_path):
    bare = tmp_path / "bare"
    bare.mkdir()
    res = subprocess.run(["bash", str(SCRIPT), str(bare)], capture_output=True, text=True)
    assert res.returncode != 0
    assert "NO_CONTEXT_INDEX" in res.stderr


# ── Task 2: path-safety guard (PATH_ESCAPE) ─────────────────────────────────
def test_dotdot_component_rejected(tmp_path):
    consumer = _make_consumer(tmp_path)
    bad = str(consumer) + "/../escape"
    res = subprocess.run(["bash", str(SCRIPT), bad], capture_output=True, text=True)
    assert res.returncode != 0
    assert "PATH_ESCAPE" in res.stderr
    # nothing copied
    assert not (consumer / ".context-index" / "scripts").exists()


def test_symlink_escape_rejected(tmp_path):
    outside = tmp_path / "outside"
    (outside / ".context-index").mkdir(parents=True)
    link = tmp_path / "linked"
    link.symlink_to(outside)  # leaf symlink whose real target is a sibling
    # The guard resolves realpath under the declared base; an escaping symlink
    # target outside the resolved consumer root is rejected before copy.
    res = subprocess.run(["bash", str(SCRIPT), str(link / "..")],
                         capture_output=True, text=True)
    assert res.returncode != 0
    assert "PATH_ESCAPE" in res.stderr


# ── Task 3: idempotent engine-owned copy ────────────────────────────────────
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


def test_rerun_removes_stale_engine_file_but_keeps_consumer_file(tmp_path):
    # Idempotent refresh is engine-OWNED: a stray file dropped INTO the engine
    # dir is reclaimed on re-run (the engine root is authoritative), while a
    # consumer file alongside the engine dir survives untouched.
    consumer = _make_consumer(tmp_path)
    assert subprocess.run(["bash", str(SCRIPT), str(consumer)]).returncode == 0
    scripts = consumer / ".context-index" / "scripts"

    stale = scripts / "engine" / "stale_left_over.py"
    stale.write_text("# stale\n")
    sibling = scripts / "my-custom.py"
    sibling.write_text("# consumer code\n")

    assert subprocess.run(["bash", str(SCRIPT), str(consumer)]).returncode == 0
    # stale engine file reclaimed (engine root is refreshed authoritatively)
    assert not stale.exists()
    # consumer file outside the engine root is preserved
    assert sibling.read_text() == "# consumer code\n"
    # engine still fully present
    assert (scripts / "engine" / "next_action.py").exists()


# ── Task 4: fixture-target verification + fail-fast error code ──────────────
def test_fixture_target_bootstrap_and_noop_rerun(tmp_path):
    # CHARTER-MANDATED fixture-target: bootstrap into a tmp copy of the eval
    # fixture (post `adev extension install` is simulated by creating
    # .context-index/). NEVER mutate the committed fixture.
    fixture_src = REPO_ROOT / "fixtures" / "adev-migrations-eval"
    if not fixture_src.is_dir():
        import pytest
        pytest.skip("adev-migrations-eval fixture not checked out")
    consumer = tmp_path / "adev-migrations-eval"
    shutil.copytree(
        fixture_src, consumer,
        ignore=shutil.ignore_patterns(".git", ".pytest_cache", "__pycache__"),
    )
    (consumer / ".context-index").mkdir(exist_ok=True)

    assert subprocess.run(["bash", str(SCRIPT), str(consumer)],
                          capture_output=True, text=True).returncode == 0
    scripts = consumer / ".context-index" / "scripts"
    # runnable engine present in the fixture
    assert (scripts / "engine" / "next_action.py").exists()
    assert (scripts / "contracts" / "migration-phases.yaml").exists()
    assert (scripts / "skills" / "migrate-orchestrate" / "orchestrate.py").exists()

    # re-run is a no-op diff over engine files
    before = (scripts / "engine" / "next_action.py").read_bytes()
    assert subprocess.run(["bash", str(SCRIPT), str(consumer)]).returncode == 0
    assert (scripts / "engine" / "next_action.py").read_bytes() == before

    # the committed fixture must be untouched: it has no .context-index/
    assert not (fixture_src / ".context-index").exists()


def test_fixture_target_engine_is_runnable(tmp_path):
    # The bootstrapped engine is RUNNABLE: a representative CLI imports and
    # responds to --help from the copied tree (sys.path = scripts/engine, since
    # the engine modules import each other by bare name).
    import sys
    fixture_src = REPO_ROOT / "fixtures" / "adev-migrations-eval"
    if not fixture_src.is_dir():
        import pytest
        pytest.skip("adev-migrations-eval fixture not checked out")
    consumer = tmp_path / "adev-migrations-eval"
    shutil.copytree(
        fixture_src, consumer,
        ignore=shutil.ignore_patterns(".git", ".pytest_cache", "__pycache__"),
    )
    (consumer / ".context-index").mkdir(exist_ok=True)
    assert subprocess.run(["bash", str(SCRIPT), str(consumer)]).returncode == 0

    engine_dir = consumer / ".context-index" / "scripts" / "engine"
    res = subprocess.run(
        [sys.executable, str(engine_dir / "next_action.py"), "--help"],
        capture_output=True, text=True, cwd=str(engine_dir),
    )
    assert res.returncode == 0, res.stderr


def test_engine_source_missing_fails_fast(tmp_path):
    # copy the bin/ script into an isolated tree WITHOUT engine sources →
    # ENGINE_SOURCE_MISSING (fail fast, before any copy).
    fake_ext = tmp_path / "ext" / "bin"
    fake_ext.mkdir(parents=True)
    shutil.copy(SCRIPT, fake_ext / "install-engine.sh")
    consumer = _make_consumer(tmp_path)
    res = subprocess.run(["bash", str(fake_ext / "install-engine.sh"), str(consumer)],
                         capture_output=True, text=True)
    assert res.returncode != 0
    assert "ENGINE_SOURCE_MISSING" in res.stderr
    # nothing copied
    assert not (consumer / ".context-index" / "scripts").exists()


# ── Task 5: install / extension-points docs presence ───────────────────────
def test_readme_documents_two_step_and_extension_points():
    readme = (REPO_ROOT / "extensions/data-migration/README.md").read_text()
    # two-step install contract
    assert "adev extension install" in readme
    assert "install-engine.sh" in readme
    # the five extension points a consumer supplies (named in SKILL_BY_PHASE)
    for point in ("source-enumeration", "lineage", "artifact-generation", "CI", "probe"):
        assert point in readme.lower() or point in readme, point
    # the inventory store install surface is documented (package + CLIs + gitignore)
    assert "inventory_query.py" in readme
    assert "inventory_write.py" in readme
    assert "inventory/inventory.db" in readme
    # credentials by name only — no inlined secret-looking literals (Principle 4)
    assert "Bearer " not in readme
    # no AI-attribution content (Principle 5)
    low = readme.lower()
    assert "co-authored-by" not in low
    assert "generated with" not in low
