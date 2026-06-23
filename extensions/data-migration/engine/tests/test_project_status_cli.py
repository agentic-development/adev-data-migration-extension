"""CLI tests for ``project_status`` — argv, ``--dry-run``, JSON summary, exit codes.

Exercises the thin CLI driver wrapping ``backend_projection.project``:

* a successful projection prints a JSON summary and exits 0;
* the desired set derives from the **inventory store** (``--store-dir``) while the
  current view + sink is the **task backend** (``--backend``) — two distinct sources;
* ``--dry-run`` computes the diff and prints the summary but issues zero StatusSink
  writes (empty ``call_log``);
* a StatusSink call failure surfaces ``BACKEND_PROJECTION_ERROR:<entity>`` on stderr
  (the entity key + sink error code only, never the raw backend message) and exits 2;
* a contract path escape is rejected (``PATH_ESCAPE``, exit 2) before any read;
* an unresolvable sink fails fast (``STATUS_SINK_UNAVAILABLE``, exit 2).
"""

import json
import shutil
from pathlib import Path

import project_status
from backends.errors import STATUS_SINK_UNAVAILABLE, BackendError
from backends.fake import FakeBackend
from backends.types import EntityRecord
from inventory.record import StoreRecord
from inventory.store import InventoryStore
from lifecycle_log import append_transition

REPO_ROOT = Path(__file__).resolve().parents[4]
EXT_ROOT = REPO_ROOT / "extensions/data-migration"
CONTRACT = EXT_ROOT / "contracts/migration-phases.yaml"

_STAGING = [
    "ingestion_pipeline:stg_customers",
    "ingestion_pipeline:stg_orders",
    "ingestion_pipeline:stg_products",
]
_SUMMARY = "transformation_pipeline:order_summary"


def _stage(tmp_path):
    dest = tmp_path / "contracts" / "migration-phases.yaml"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(CONTRACT, dest)
    log_dir = tmp_path / "lifecycle-state"
    log_dir.mkdir(parents=True, exist_ok=True)
    return dest, log_dir


def _stamp(tmp_path, log_dir, entity, to):
    slug = entity.split(":", 1)[1]
    append_transition(
        tmp_path, log_dir / f"{slug}.jsonl", entity=entity, from_="P_UNKNOWN", to=to
    )


def _backend():
    be = FakeBackend()
    be.register_entities(
        [EntityRecord(id=s, entity_type="ingestion_pipeline") for s in _STAGING]
        + [
            EntityRecord(
                id=_SUMMARY,
                entity_type="transformation_pipeline",
                upstreams=list(_STAGING),
            )
        ]
    )
    return be


def _args(tmp_path, contract, log_dir, *extra):
    return project_status._build_parser().parse_args(
        [
            "--project-root",
            str(tmp_path),
            "--contract",
            str(contract),
            "--log-dir",
            str(log_dir),
            *extra,
        ]
    )


def test_cli_projects_and_summarizes(tmp_path, capsys):
    contract, log_dir = _stage(tmp_path)
    be = _backend()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")  # order_summary blocked
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")

    code = project_status.run(_args(tmp_path, contract, log_dir), source=be, sink=be)
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    # The CLI emits a structured JSON summary of mutation counts.
    assert summary["status_upserts"] >= 1
    assert summary["blocked_reasons"] >= 1
    assert summary["edge_syncs"] == 1
    assert summary["dry_run"] is False
    # The projection actually wrote (non-empty call_log).
    assert any(n == "upsert_status" for n, _ in be.call_log)


def test_dry_run_writes_nothing(tmp_path, capsys):
    contract, log_dir = _stage(tmp_path)
    be = _backend()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")

    code = project_status.run(
        _args(tmp_path, contract, log_dir, "--dry-run"), source=be, sink=be
    )
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["dry_run"] is True
    # Would-be mutations are reported, but NO StatusSink write was issued.
    assert summary["status_upserts"] >= 1
    mutating = [n for n, _ in be.call_log if n in {"upsert_status", "set_blocked_reason", "sync_edges"}]
    assert mutating == []


class _FailingSink:
    """A StatusSink whose first upsert raises a raw (credential-shaped) error."""

    def __init__(self, source):
        self._source = source

    def list_entities(self):
        return self._source.list_entities()

    def edges(self):
        return self._source.edges()

    def upsert_status(self, entity_id, phase, state):
        raise RuntimeError("psycopg2: password=hunter2 connection refused")

    def set_blocked_reason(self, entity_id, reason):  # pragma: no cover
        raise RuntimeError("unreachable")

    def sync_edges(self, edges):  # pragma: no cover
        pass


def test_backend_projection_error_exit_2(tmp_path):
    import pytest

    contract, log_dir = _stage(tmp_path)
    be = _backend()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")
    sink = _FailingSink(be)

    # run() raises the named, exit-coded error; main() maps it to stderr + exit code.
    with pytest.raises(BackendError) as exc_info:
        project_status.run(_args(tmp_path, contract, log_dir), source=be, sink=sink)
    rendered = str(exc_info.value)
    assert exc_info.value.exit_code == 2
    assert rendered.startswith("BACKEND_PROJECTION_ERROR:")
    # An entity key is named; the raw backend message / credential is NEVER echoed.
    assert "hunter2" not in rendered
    assert "password" not in rendered
    assert "psycopg2" not in rendered


def test_path_escape_exit_2(tmp_path):
    import pytest
    from path_safety import PathEscape

    _contract, log_dir = _stage(tmp_path)
    be = _backend()
    # A contract path escaping the project root must be rejected before any read.
    escaping = project_status._build_parser().parse_args(
        [
            "--project-root",
            str(tmp_path),
            "--contract",
            "../../../etc/passwd",
            "--log-dir",
            str(log_dir),
        ]
    )
    with pytest.raises(PathEscape) as exc_info:
        project_status.run(escaping, source=be, sink=be)
    assert exc_info.value.exit_code == 2
    assert str(exc_info.value).startswith("PATH_ESCAPE")


def test_status_sink_unavailable_exit_2(tmp_path):
    import pytest

    contract, log_dir = _stage(tmp_path)
    be = _backend()

    # A source that resolves but offers no StatusSink role -> fail fast.
    class _ReadOnly:
        def list_entities(self):
            return be.list_entities()

    with pytest.raises(BackendError) as exc_info:
        project_status.run(
            _args(tmp_path, contract, log_dir), source=_ReadOnly(), sink=None
        )
    assert exc_info.value.exit_code == 2
    assert str(exc_info.value).startswith(STATUS_SINK_UNAVAILABLE)


def test_main_resolves_backend_via_factory(tmp_path, capsys):
    contract, log_dir = _stage(tmp_path)
    # With --backend fake, main() resolves a FakeBackend serving both roles. No entities
    # registered -> a trivially empty but successful projection (exit 0, summary printed).
    code = project_status.main(
        [
            "--project-root",
            str(tmp_path),
            "--contract",
            str(contract),
            "--log-dir",
            str(log_dir),
            "--backend",
            "fake",
        ]
    )
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["status_upserts"] == 0
    assert summary["edge_syncs"] == 0


def test_unknown_backend_exit_2(tmp_path, capsys):
    contract, log_dir = _stage(tmp_path)
    code = project_status.main(
        [
            "--project-root",
            str(tmp_path),
            "--contract",
            str(contract),
            "--log-dir",
            str(log_dir),
            "--backend",
            "nope",
        ]
    )
    err = capsys.readouterr().err
    assert code == 2
    assert err.startswith("UNKNOWN_BACKEND")


# ---------------------------------------------------------------------------
# Two-source model: desired from the inventory store (--store-dir), current +
# sink from the task backend (--backend).
# ---------------------------------------------------------------------------


def _seed_store(tmp_path):
    InventoryStore(tmp_path, "inventory").write(
        [StoreRecord(id=s, entity_type="ingestion_pipeline") for s in _STAGING]
        + [
            StoreRecord(
                id=_SUMMARY,
                entity_type="transformation_pipeline",
                upstreams=list(_STAGING),
            )
        ]
    )


def test_desired_from_store_current_from_backend(tmp_path, capsys):
    # Desired topology/status derive from the seeded STORE; the backend (current + sink)
    # has the entities registered but no phase status. project() must upsert the
    # store-derived truth onto the backend.
    contract, log_dir = _stage(tmp_path)
    _seed_store(tmp_path)
    backend = _backend()  # entities registered; distinct from the store
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "VERIFY")

    # Inject ONLY the sink (the backend); desired source defaults to the store.
    code = project_status.run(
        _args(tmp_path, contract, log_dir), sink=backend
    )
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["status_upserts"] >= len(_STAGING)
    projected = {p[1][0] for p in backend.call_log if p[0] == "upsert_status"}
    assert set(_STAGING) <= projected


def test_store_dir_flag_parsed(tmp_path):
    contract, log_dir = _stage(tmp_path)
    args = project_status._build_parser().parse_args(
        [
            "--project-root",
            str(tmp_path),
            "--contract",
            str(contract),
            "--log-dir",
            str(log_dir),
            "--store-dir",
            "inventory",
        ]
    )
    assert args.store_dir == "inventory"


def test_dry_run_two_source_no_writes(tmp_path, capsys):
    # --dry-run still issues zero StatusSink writes with the two-source model.
    contract, log_dir = _stage(tmp_path)
    _seed_store(tmp_path)
    backend = _backend()
    for s in _STAGING:
        _stamp(tmp_path, log_dir, s, "LOAD")
    _stamp(tmp_path, log_dir, _SUMMARY, "MODEL")

    code = project_status.run(
        _args(tmp_path, contract, log_dir, "--dry-run"), sink=backend
    )
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["dry_run"] is True
    assert summary["status_upserts"] >= 1
    mutating = [
        n
        for n, _ in backend.call_log
        if n in {"upsert_status", "set_blocked_reason", "sync_edges"}
    ]
    assert mutating == []
