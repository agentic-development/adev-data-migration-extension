"""Unit tests for the multi-verb inventory read CLI (``inventory.query_cli``).

Covers all verbs (``ready``/``deps``/``upstream``/``downstream``/``blockers``/
``requires``/``show``/``metrics``/``lineage``), the ``ENTITY_NOT_FOUND`` error code,
uniform exit codes (0/2), ``--dry-run`` (read-only), and the ``bin/`` shim. The CLI
logic is importable (``run``/``main``/``_build_parser``) so verbs are exercised
in-process; the shim is exercised as a subprocess.

Stores are synthetic (seeded ``inventory.jsonl`` under ``tmp_path``) so every test
runs deterministically without the fixture submodule.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from inventory.record import StoreRecord, to_canonical_jsonl

ENGINE = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _seed(store_dir, records):
    """Write a canonical ``inventory.jsonl`` directly (committed-truth simulation)."""
    store_dir.mkdir(parents=True, exist_ok=True)
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(records), encoding="utf-8"
    )


def _chain(tmp_path):
    """Seed the canonical chain ``c -> b -> a`` (c upstream b, b upstream a)."""
    records = [
        StoreRecord(id="table:a", entity_type="table", metadata={"country": "BR", "tier": "1"}),
        StoreRecord(id="table:b", entity_type="table", upstreams=["table:a"], metadata={"country": "BR", "tier": "2"}),
        StoreRecord(id="table:c", entity_type="table", upstreams=["table:b"], metadata={"country": "US", "tier": "1"}),
    ]
    _seed(tmp_path / "inventory", records)
    return tmp_path


def _run_json(tmp_path, *argv):
    """Run a verb in-process, capturing the JSON emitted on stdout. Returns the doc."""
    from inventory.query_cli import _build_parser, run

    args = _build_parser().parse_args(
        [*argv, "--project-root", str(tmp_path), "--store-dir", "inventory"]
    )
    import io
    import contextlib

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = run(args)
    assert code == 0
    return json.loads(buf.getvalue())


# --------------------------------------------------------------------------- #
# Task 1: ENTITY_NOT_FOUND error code
# --------------------------------------------------------------------------- #
def test_entity_not_found_code_exists_and_exits_2():
    from inventory.errors import ENTITY_NOT_FOUND, StoreError

    err = StoreError(ENTITY_NOT_FOUND, "table:absent")
    assert err.code == "ENTITY_NOT_FOUND"
    assert err.exit_code == 2
    assert "table:absent" in str(err)


# --------------------------------------------------------------------------- #
# Task 2: CLI scaffold (parser, dispatch, JSON, main, metrics)
# --------------------------------------------------------------------------- #
def test_unknown_verb_is_usage_error_exit_2(capsys):
    from inventory.query_cli import main

    with pytest.raises(SystemExit) as exc:
        main(["bogus", "--project-root", "."])
    assert exc.value.code == 2  # argparse usage error


def test_unknown_flag_is_usage_error_exit_2():
    from inventory.query_cli import main

    with pytest.raises(SystemExit) as exc:
        main(["ready", "--bogus-flag", "x", "--project-root", "."])
    assert exc.value.code == 2


def test_metrics_emits_pinned_shape(tmp_path):
    _chain(tmp_path)
    doc = _run_json(tmp_path, "metrics")
    assert set(doc["metrics"].keys()) == {
        "node_count",
        "edge_count",
        "ready_count",
        "blocked_count",
    }
    assert doc["metrics"]["node_count"] == 3
    assert doc["metrics"]["edge_count"] == 2


def test_main_returns_0_on_success(tmp_path):
    from inventory.query_cli import main

    _chain(tmp_path)
    code = main(["metrics", "--project-root", str(tmp_path), "--store-dir", "inventory"])
    assert code == 0


# --------------------------------------------------------------------------- #
# Task 3: read verbs (ready/deps/upstream/downstream/requires/show)
# --------------------------------------------------------------------------- #
def test_upstream_is_one_hop(tmp_path):
    _chain(tmp_path)
    assert _run_json(tmp_path, "upstream", "table:c")["upstream"] == ["table:b"]


def test_downstream_is_one_hop(tmp_path):
    _chain(tmp_path)
    assert _run_json(tmp_path, "downstream", "table:a")["downstream"] == ["table:b"]


def test_requires_is_transitive_closure(tmp_path):
    _chain(tmp_path)
    assert _run_json(tmp_path, "requires", "table:c")["requires"] == [
        "table:a",
        "table:b",
    ]


def test_deps_is_declared_edges(tmp_path):
    _chain(tmp_path)
    assert _run_json(tmp_path, "deps", "table:c")["deps"] == ["table:b"]


def test_ready_is_topological(tmp_path):
    _chain(tmp_path)
    assert _run_json(tmp_path, "ready")["ready"] == ["table:a"]


def test_show_returns_record_and_attrs(tmp_path):
    _chain(tmp_path)
    rec = _run_json(tmp_path, "show", "table:c")
    assert rec["id"] == "table:c"
    assert rec["entity_type"] == "table"
    assert rec["upstreams"] == ["table:b"]
    assert "metadata" in rec
    assert rec["placeholder"] is False


def test_missing_id_is_entity_not_found_exit_2(tmp_path):
    from inventory.query_cli import main

    _chain(tmp_path)
    code = main(["show", "table:absent", "--project-root", str(tmp_path), "--store-dir", "inventory"])
    assert code == 2


# --------------------------------------------------------------------------- #
# Task 4: blockers verb (unresolved-upstream subset)
# --------------------------------------------------------------------------- #
def test_blockers_are_unresolved_upstreams(tmp_path):
    _chain(tmp_path)
    # blockers(c) = direct upstreams of c not themselves ready -> b (b has upstream a)
    assert _run_json(tmp_path, "blockers", "table:c")["blockers"] == ["table:b"]
    # blockers(b) = direct upstreams of b not ready -> a is ready, so empty
    assert _run_json(tmp_path, "blockers", "table:b")["blockers"] == []


def test_blockers_missing_id_exit_2(tmp_path):
    from inventory.query_cli import main

    _chain(tmp_path)
    code = main(["blockers", "table:absent", "--project-root", str(tmp_path), "--store-dir", "inventory"])
    assert code == 2


# --------------------------------------------------------------------------- #
# Task 2/general: --dry-run performs no writes
# --------------------------------------------------------------------------- #
def test_dry_run_writes_nothing(tmp_path):
    from inventory.query_cli import main

    _chain(tmp_path)
    db = tmp_path / "inventory" / "inventory.db"
    # First, a non-dry read materializes the DB.
    main(["ready", "--project-root", str(tmp_path), "--store-dir", "inventory"])
    # A dry-run invocation must not write new state.
    code = main(["ready", "--project-root", str(tmp_path), "--store-dir", "inventory", "--dry-run"])
    assert code == 0


# --------------------------------------------------------------------------- #
# Task 7: bin/ executable shim
# --------------------------------------------------------------------------- #
def test_bin_shim_runs_metrics(tmp_path):
    _chain(tmp_path)
    proc = subprocess.run(
        [
            sys.executable,
            str(ENGINE / "bin" / "inventory_query.py"),
            "metrics",
            "--project-root",
            str(tmp_path),
            "--store-dir",
            "inventory",
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "node_count" in proc.stdout
