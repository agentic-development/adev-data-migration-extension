"""Escaping + well-formedness tests for ``lineage --format dot|json``.

``lineage`` emits a **backend-neutral** graph (the charter defers rendered diagrams).
Every node id/label must be escaped so an id/label containing quotes, backslashes, or
newlines cannot terminate a DOT node statement or inject a new one, and JSON output
must always parse back. The id grammar already forbids control chars in real ids, so
escaping is defense-in-depth — exercised here directly against the ``_dot_escape``
helper with crafted metacharacter strings, plus end-to-end well-formedness.
"""

import contextlib
import io
import json

from inventory.record import StoreRecord, to_canonical_jsonl


def _seed(store_dir, records):
    store_dir.mkdir(parents=True, exist_ok=True)
    (store_dir / "inventory.jsonl").write_text(
        to_canonical_jsonl(records), encoding="utf-8"
    )


def _chain(tmp_path):
    _seed(
        tmp_path / "inventory",
        [
            StoreRecord(id="table:a", entity_type="table"),
            StoreRecord(id="table:b", entity_type="table", upstreams=["table:a"]),
        ],
    )
    return tmp_path


def _run_raw(tmp_path, *argv):
    from inventory.query_cli import _build_parser, run

    args = _build_parser().parse_args(
        [*argv, "--project-root", str(tmp_path), "--store-dir", "inventory"]
    )
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = run(args)
    assert code == 0
    return buf.getvalue()


# --------------------------------------------------------------------------- #
# JSON format: valid + complete
# --------------------------------------------------------------------------- #
def test_lineage_json_is_valid_and_complete(tmp_path):
    _chain(tmp_path)
    doc = json.loads(_run_raw(tmp_path, "lineage", "--format", "json"))
    assert "nodes" in doc and "edges" in doc
    ids = {n["id"] for n in doc["nodes"]}
    assert ids == {"table:a", "table:b"}
    assert {"from": "table:b", "to": "table:a"} in doc["edges"]


def test_lineage_default_format_is_json(tmp_path):
    _chain(tmp_path)
    doc = json.loads(_run_raw(tmp_path, "lineage"))
    assert "nodes" in doc and "edges" in doc


# --------------------------------------------------------------------------- #
# DOT format: single well-formed digraph, escaped ids
# --------------------------------------------------------------------------- #
def test_lineage_dot_is_single_digraph(tmp_path):
    _chain(tmp_path)
    out = _run_raw(tmp_path, "lineage", "--format", "dot")
    assert out.count("digraph") == 1
    assert '"table:a"' in out
    assert '"table:b" -> "table:a"' in out


# --------------------------------------------------------------------------- #
# _dot_escape: defense-in-depth against quote/newline/backslash injection
# --------------------------------------------------------------------------- #
def test_dot_escape_neutralizes_quote():
    from inventory.query_cli import _dot_escape

    # A double-quote must be backslash-escaped so it cannot close a node statement.
    escaped = _dot_escape('a"b')
    assert '\\"' in escaped
    assert escaped == 'a\\"b'


def test_dot_escape_neutralizes_backslash():
    from inventory.query_cli import _dot_escape

    assert _dot_escape("a\\b") == "a\\\\b"


def test_dot_escape_neutralizes_newline():
    from inventory.query_cli import _dot_escape

    escaped = _dot_escape("a\nb")
    assert "\n" not in escaped
    assert escaped == "a\\nb"


def test_dot_escape_injection_payload_is_inert():
    from inventory.query_cli import _dot_escape

    # An attempted node-statement break / injection is fully escaped (no raw quote/nl).
    payload = 'x"]; malicious [label="y\n'
    escaped = _dot_escape(payload)
    assert "\n" not in escaped
    # The only quotes present are escaped (preceded by a backslash).
    assert '"' not in escaped.replace('\\"', "")
