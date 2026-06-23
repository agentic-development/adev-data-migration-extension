"""Unit tests for the adev-native backend adapter and its Node board bridge.

Task 1 covers the Node<->Python seam: the bridge round-trips a board op against a
scratch board and surfaces ``STATUS_SINK_UNAVAILABLE`` when the board cannot be
resolved. Later tasks add the ``AdevNativeBackend`` role tests below.

Every test runs against a ``scratch_board`` temp root — never a real board.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from .scratch_board import adev_root, scratch_board

_HERE = Path(__file__).resolve().parent
_BRIDGE = _HERE.parent / "adev_board_bridge.mjs"

# The bridge needs adev's issue-board lib; we locate it by the ADEV_ROOT name.
_ADEV_ROOT = adev_root()
_needs_board = pytest.mark.skipif(
    _ADEV_ROOT is None,
    reason="ADEV_ROOT not set — cannot resolve the adev issue-board lib",
)


def _run_bridge(op: str, payload: dict, *, env_extra: dict | None = None):
    """Invoke the bridge via argv (shell=False), feeding JSON on stdin."""
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        ["node", str(_BRIDGE), op],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        shell=False,
    )


@_needs_board
def test_bridge_create_epic_then_list_round_trips():
    with scratch_board() as root:
        created = _run_bridge(
            "create-epic",
            {"project_root": root, "args": {"title": "Migration board"}},
        )
        assert created.returncode == 0, created.stderr
        epic = json.loads(created.stdout.strip())
        assert epic.get("title") == "Migration board"
        assert epic.get("id")

        listed = _run_bridge("list-epics", {"project_root": root, "args": {}})
        assert listed.returncode == 0, listed.stderr
        epics = json.loads(listed.stdout.strip())
        assert any(e.get("id") == epic["id"] for e in epics)


@_needs_board
def test_bridge_create_issue_then_list_round_trips():
    with scratch_board() as root:
        created = _run_bridge(
            "create",
            {"project_root": root, "args": {"title": "model:stg_orders"}},
        )
        assert created.returncode == 0, created.stderr
        issue = json.loads(created.stdout.strip())
        assert issue.get("title") == "model:stg_orders"
        assert issue.get("id")

        listed = _run_bridge("list", {"project_root": root, "args": {}})
        assert listed.returncode == 0, listed.stderr
        issues = json.loads(listed.stdout.strip())
        assert any(i.get("title") == "model:stg_orders" for i in issues)


@_needs_board
def test_bridge_missing_manifest_emits_status_sink_unavailable(tmp_path):
    # A root with no .context-index/manifest.yaml cannot resolve a manager.
    result = _run_bridge(
        "list", {"project_root": str(tmp_path), "args": {}}
    )
    assert result.returncode != 0
    payload = json.loads(result.stdout.strip())
    assert payload == {"error": "STATUS_SINK_UNAVAILABLE"}
    # No raw stack trace leaked anywhere in the bridge's output.
    combined = result.stdout + result.stderr
    assert "at Object." not in combined
    assert "Error:" not in combined
    assert ".mjs:" not in combined


# ---------------------------------------------------------------------------
# Task 2: EntityRegistrar over the board (register_entities / create_edges)
# ---------------------------------------------------------------------------


@_needs_board
def test_register_entities_creates_one_issue_per_entity_keyed_by_id():
    from .. import AdevNativeBackend
    from ..types import EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        result = be.register_entities([
            EntityRecord(id="model:stg_orders", entity_type="model"),
            EntityRecord(
                id="model:order_summary",
                entity_type="model",
                upstreams=["model:stg_orders"],
            ),
        ])
        assert set(result.created) == {"model:stg_orders", "model:order_summary"}
        assert result.unchanged == []


@_needs_board
def test_register_entities_is_idempotent_no_duplicate_issues():
    from .. import AdevNativeBackend
    from ..types import EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        recs = [EntityRecord(id="model:stg_orders", entity_type="model")]
        be.register_entities(recs)
        second = be.register_entities(recs)
        assert second.created == []
        assert second.unchanged == ["model:stg_orders"]
        # Re-run created no duplicate issue on the board.
        listed = _run_bridge("list", {"project_root": root, "args": {}})
        issues = json.loads(listed.stdout.strip())
        keyed = [i for i in issues if i.get("title") == "model:stg_orders"]
        assert len(keyed) == 1


@_needs_board
def test_create_edges_links_downstream_to_upstream_idempotent():
    from .. import AdevNativeBackend
    from ..types import DependencyEdge, EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        be.register_entities([
            EntityRecord(id="model:stg_orders", entity_type="model"),
            EntityRecord(id="model:order_summary", entity_type="model"),
        ])
        edge = DependencyEdge(from_="model:order_summary", to="model:stg_orders")
        first = be.create_edges([edge])
        assert first.created == [edge]
        assert first.unchanged == []
        second = be.create_edges([edge])
        assert second.created == []
        assert second.unchanged == [edge]


@_needs_board
def test_register_entities_rejects_malformed_id():
    from .. import AdevNativeBackend, BackendError
    from ..errors import INVALID_ENTITY_ID
    from ..types import EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        with pytest.raises(BackendError) as exc:
            be.register_entities([EntityRecord(id="BadId", entity_type="model")])
        assert exc.value.code == INVALID_ENTITY_ID
        assert exc.value.exit_code == 2


# ---------------------------------------------------------------------------
# Task 3: EntitySource over the board (list_entities)
# ---------------------------------------------------------------------------


@_needs_board
def test_list_entities_reconstructs_records_and_upstreams():
    from .. import AdevNativeBackend
    from ..types import DependencyEdge, EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        be.register_entities([
            EntityRecord(id="model:stg_orders", entity_type="model"),
            EntityRecord(id="model:order_summary", entity_type="model"),
        ])
        be.create_edges([
            DependencyEdge(from_="model:order_summary", to="model:stg_orders"),
        ])

        listed = {rec.id: rec for rec in be.list_entities()}
        assert set(listed) == {"model:stg_orders", "model:order_summary"}
        assert listed["model:order_summary"].entity_type == "model"
        assert listed["model:order_summary"].upstreams == ["model:stg_orders"]
        assert listed["model:stg_orders"].upstreams == []


@_needs_board
def test_list_entities_excludes_non_migration_issues():
    from .. import AdevNativeBackend
    from ..types import EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        be.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
        # A plain non-keyed issue (no "<type>:<slug>" title) is not a migration entity.
        _run_bridge("create", {"project_root": root, "args": {"title": "housekeeping"}})

        ids = {rec.id for rec in be.list_entities()}
        assert ids == {"model:stg_orders"}


# ---------------------------------------------------------------------------
# Task 4: StatusSink over the board (upsert_status / set_blocked_reason / sync_edges)
# ---------------------------------------------------------------------------


@_needs_board
def test_upsert_status_sets_phase_and_state_idempotently():
    from .. import AdevNativeBackend
    from ..types import EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        be.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
        be.upsert_status("model:stg_orders", "translate", "done")
        be.upsert_status("model:stg_orders", "translate", "done")  # idempotent re-call

        rec = {r.id: r for r in be.list_entities()}["model:stg_orders"]
        assert rec.phase_status == "translate"
        assert rec.state == "done"


@_needs_board
def test_upsert_status_rejects_state_outside_enum():
    from .. import AdevNativeBackend, BackendError
    from ..errors import INVALID_STATE
    from ..types import EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        be.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
        with pytest.raises(BackendError) as exc:
            be.upsert_status("model:stg_orders", "translate", "bogus")
        assert exc.value.code == INVALID_STATE
        assert exc.value.exit_code == 2


@_needs_board
def test_set_blocked_reason_sets_field_and_rejects_non_enumerated():
    from .. import AdevNativeBackend, BackendError
    from ..errors import INVALID_STATE
    from ..types import EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        be.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
        be.upsert_status("model:stg_orders", "translate", "blocked")
        be.set_blocked_reason("model:stg_orders", "upstream-not-ready")

        rec = {r.id: r for r in be.list_entities()}["model:stg_orders"]
        assert rec.blocked_reason == "upstream-not-ready"

        # A non-enumerated reason raises the single canonical INVALID_STATE
        # code (NOT a separate INVALID_REASON).
        with pytest.raises(BackendError) as exc:
            be.set_blocked_reason("model:stg_orders", "not-a-reason")
        assert exc.value.code == INVALID_STATE
        assert exc.value.exit_code == 2


@_needs_board
def test_sync_edges_converges_add_missing_remove_stale():
    from .. import AdevNativeBackend
    from ..types import DependencyEdge, EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        be.register_entities([
            EntityRecord(id="model:order_summary", entity_type="model"),
            EntityRecord(id="model:stg_orders", entity_type="model"),
            EntityRecord(id="model:stg_customers", entity_type="model"),
            EntityRecord(id="model:stg_products", entity_type="model"),
        ])
        e1 = DependencyEdge(from_="model:order_summary", to="model:stg_orders")
        e2 = DependencyEdge(from_="model:order_summary", to="model:stg_customers")
        e3 = DependencyEdge(from_="model:order_summary", to="model:stg_products")
        be.create_edges([e1, e2])
        be.sync_edges([e1, e3])  # e2 removed (stale), e3 added (missing)

        rec = {r.id: r for r in be.list_entities()}["model:order_summary"]
        assert set(rec.upstreams) == {"model:stg_orders", "model:stg_products"}
        # No duplicate links.
        assert len(rec.upstreams) == 2


# ---------------------------------------------------------------------------
# Task 5: Named-error mapping
# ---------------------------------------------------------------------------


def test_error_codes_exist_in_errors_module():
    from ..errors import BACKEND_PROJECTION_ERROR, STATUS_SINK_UNAVAILABLE

    assert STATUS_SINK_UNAVAILABLE == "STATUS_SINK_UNAVAILABLE"
    assert BACKEND_PROJECTION_ERROR == "BACKEND_PROJECTION_ERROR"


@_needs_board
def test_unresolvable_board_raises_status_sink_unavailable(tmp_path):
    # A project root with no .context-index/manifest.yaml cannot instantiate
    # getIssueManager -> STATUS_SINK_UNAVAILABLE (exit 2), surfaced from a role call.
    from .. import AdevNativeBackend, BackendError
    from ..errors import STATUS_SINK_UNAVAILABLE

    be = AdevNativeBackend(project_root=str(tmp_path))
    with pytest.raises(BackendError) as exc:
        be.list_entities()
    assert exc.value.code == STATUS_SINK_UNAVAILABLE
    assert exc.value.exit_code == 2


# ---------------------------------------------------------------------------
# metadata round-trip (entity-metadata-field spec): the opaque bag packs into
# the notes field as a whitespace-free token and reconstructs losslessly.
# ---------------------------------------------------------------------------


@_needs_board
def test_adev_native_round_trips_metadata():
    from .. import AdevNativeBackend
    from ..types import EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        md = {"migration_class": "incremental", "src": {"sys": "legacy"}, "n": [1, 2]}
        be.register_entities(
            [EntityRecord(id="model:o", entity_type="model", metadata=md)]
        )
        rec = {r.id: r for r in be.list_entities()}["model:o"]
        assert rec.metadata == md


@_needs_board
def test_adev_native_legacy_record_without_metadata_reads_empty(monkeypatch):
    # A pre-existing issue whose notes carry no metadata token reads as {}
    # (back-compat). Co-resident with the phase/state tokens.
    from .. import AdevNativeBackend
    from ..types import EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        be.register_entities(
            [EntityRecord(id="model:legacy", entity_type="model")]
        )
        be.upsert_status("model:legacy", "translate", "done")
        rec = {r.id: r for r in be.list_entities()}["model:legacy"]
        assert rec.metadata == {}
        assert rec.phase_status == "translate"
        assert rec.state == "done"


@_needs_board
def test_adev_native_rejects_non_serializable_metadata(monkeypatch):
    from .. import AdevNativeBackend, BackendError
    from ..errors import INVALID_METADATA
    from ..types import EntityRecord

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)
        with pytest.raises(BackendError) as exc:
            be.register_entities(
                [EntityRecord(id="model:o", entity_type="model", metadata={"bad": object()})]
            )
        assert exc.value.code == INVALID_METADATA
        assert "bad" in exc.value.message


@_needs_board
def test_runtime_board_failure_raises_projection_error_bounded(monkeypatch):
    # A runtime board-call failure surfaces BACKEND_PROJECTION_ERROR with a
    # suffix bounded to <=128 chars and NO raw stack/token in the message.
    from .. import AdevNativeBackend, BackendError
    from ..errors import BACKEND_PROJECTION_ERROR

    with scratch_board() as root:
        be = AdevNativeBackend(project_root=root)

        long_detail = "x" * 500

        class _FakeProc:
            returncode = 2
            stdout = json.dumps(
                {"error": "BACKEND_PROJECTION_ERROR", "detail": long_detail}
            )
            stderr = ""

        monkeypatch.setattr(subprocess, "run", lambda *a, **k: _FakeProc())
        with pytest.raises(BackendError) as exc:
            be.list_entities()
        assert exc.value.code == BACKEND_PROJECTION_ERROR
        assert exc.value.exit_code == 2
        assert len(exc.value.message) <= 128
        # No raw stack/token leaked.
        assert "Traceback" not in exc.value.message
        assert "\n" not in exc.value.message
