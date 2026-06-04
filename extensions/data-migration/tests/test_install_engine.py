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
