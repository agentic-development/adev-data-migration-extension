"""Fixture-target acceptance (charter non-negotiable) for the inventory read CLI.

Materializes the ``adev-migrations-eval`` canonical entity set — three
``ingestion_pipeline`` staging entities feeding one
``transformation_pipeline:order_summary`` — into a ``tmp_path`` store, then exercises
**every** verb (``ready``/``deps``/``upstream``/``downstream``/``blockers``/
``requires``/``show``/``metrics``/``lineage``) through ``inventory.query_cli``,
asserting exit 0 + well-formed JSON, plus the known topology for a representative
entity. Mirrors ``test_inventory_graph_fixture_target.py`` (same canonical set,
same skip-if-absent guard). Skips gracefully when the fixture submodule is absent.
"""

import contextlib
import io
import json
from pathlib import Path

import pytest

from inventory.record import StoreRecord, to_canonical_jsonl

REPO_ROOT = Path(__file__).resolve().parents[4]
FIXTURE_ROOT = REPO_ROOT / "fixtures" / "adev-migrations-eval"

_STAGING = [
    "ingestion_pipeline:stg_customers",
    "ingestion_pipeline:stg_orders",
    "ingestion_pipeline:stg_products",
]
_SUMMARY = "transformation_pipeline:order_summary"

pytestmark = pytest.mark.skipif(
    not (FIXTURE_ROOT / "dbt_project").exists(),
    reason="adev-migrations-eval fixture submodule not checked out",
)


def _fixture_records():
    return [
        StoreRecord(id=s, entity_type="ingestion_pipeline", metadata={"country": "BR"})
        for s in _STAGING
    ] + [
        StoreRecord(
            id=_SUMMARY,
            entity_type="transformation_pipeline",
            upstreams=list(_STAGING),
            metadata={"warehouse": "ENV_WAREHOUSE_NAME", "country": "BR"},
        )
    ]


def _seed(store_dir):
    store_dir.mkdir(parents=True, exist_ok=True)
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(_fixture_records()), encoding="utf-8"
    )


def _run(tmp_path, *argv):
    """Run a verb in-process; return ``(exit_code, raw_stdout)``."""
    from inventory.query_cli import _build_parser, run

    args = _build_parser().parse_args(
        [*argv, "--project-root", str(tmp_path), "--store-dir", "inventory"]
    )
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = run(args)
    return code, buf.getvalue()


def test_every_verb_runs_against_eval_fixture(tmp_path):
    _seed(tmp_path / "inventory")

    set_verbs = [("ready",), ("metrics",), ("lineage", "--format", "json")]
    id_verbs = [
        ("deps", _SUMMARY),
        ("upstream", _SUMMARY),
        ("downstream", _STAGING[0]),
        ("blockers", _SUMMARY),
        ("requires", _SUMMARY),
        ("show", _SUMMARY),
    ]
    for argv in set_verbs + id_verbs:
        code, out = _run(tmp_path, *argv)
        assert code == 0, f"{argv} exited {code}"
        json.loads(out)  # every JSON verb emits parseable stdout

    # lineage dot is well-formed (single digraph, not JSON).
    code, dot = _run(tmp_path, "lineage", "--format", "dot")
    assert code == 0
    assert dot.count("digraph") == 1


def test_fixture_topology_is_correct(tmp_path):
    _seed(tmp_path / "inventory")

    # The three staging entities are the topological frontier; order_summary is not.
    _, ready = _run(tmp_path, "ready")
    assert json.loads(ready)["ready"] == sorted(_STAGING)

    # order_summary's declared deps / one-hop upstream / transitive closure are the
    # three staging entities (a one-level fixture, so deps == upstream == requires).
    _, deps = _run(tmp_path, "deps", _SUMMARY)
    assert json.loads(deps)["deps"] == sorted(_STAGING)
    _, up = _run(tmp_path, "upstream", _SUMMARY)
    assert json.loads(up)["upstream"] == sorted(_STAGING)
    _, req = _run(tmp_path, "requires", _SUMMARY)
    assert json.loads(req)["requires"] == sorted(_STAGING)

    # blockers = direct upstreams NOT themselves topologically ready. All three
    # staging entities have no upstreams, so they ARE ready -> none block
    # order_summary (topological definition, no phase state — Principle 2).
    _, blk = _run(tmp_path, "blockers", _SUMMARY)
    assert json.loads(blk)["blockers"] == []


def test_attr_filter_runs_against_fixture(tmp_path):
    _seed(tmp_path / "inventory")
    # Every fixture entity carries country=BR; filtering ready by it is a no-op subset.
    _, out = _run(tmp_path, "ready", "--attr", "country=BR")
    assert json.loads(out)["ready"] == sorted(_STAGING)
    _, none = _run(tmp_path, "ready", "--attr", "country=US")
    assert json.loads(none)["ready"] == []
