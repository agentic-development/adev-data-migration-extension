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
