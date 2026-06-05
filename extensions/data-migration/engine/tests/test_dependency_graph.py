"""Unit tests for the cross-entity dependency-graph layer.

Covers the new named error codes (Task 1), then the ``dependency_graph`` library
itself (Task 2): edge derivation, the entity-count guard, DFS cycle detection with
a bounded member list, and the ordered-phase comparator.
"""

import pytest

import dependency_graph as dg
from backends.errors import ENTITY_SOURCE_UNAVAILABLE, BackendError
from backends.types import DependencyEdge, EntityRecord
from lifecycle_errors import DEPENDENCY_CYCLE, ENTITY_SET_TOO_LARGE, LifecycleError
from phase_contract import load_contract


# A minimal in-memory contract with two ordered enums, used by the comparator tests.
def _make_contract(tmp_path):
    contract_path = tmp_path / "contracts" / "migration-phases.yaml"
    contract_path.parent.mkdir(parents=True, exist_ok=True)
    contract_path.write_text(
        "schema: migration-phases@1\n"
        "entity_types:\n"
        "  ingestion_pipeline:\n"
        "    phases:\n"
        "      - name: ENUMERATE\n"
        "        driver: {name: a, kind: cli, command: ['x']}\n"
        "      - name: LOAD\n"
        "        driver: {name: b, kind: cli, command: ['x']}\n"
        "      - name: VERIFY\n"
        "        driver: {name: c, kind: cli, command: ['x']}\n"
        "  transformation_pipeline:\n"
        "    phases:\n"
        "      - name: MODEL\n"
        "        driver: {name: d, kind: cli, command: ['x']}\n"
        "      - name: GENERATE\n"
        "        driver: {name: e, kind: cli, command: ['x']}\n"
        "dependencies:\n"
        "  default_required_upstream_phase: VERIFY\n",
        encoding="utf-8",
    )
    return load_contract(tmp_path, contract_path)


class _FakeSource:
    """A bare EntitySource double returning a fixed list (or raising)."""

    def __init__(self, entities=None, raises=None):
        self._entities = entities or []
        self._raises = raises

    def list_entities(self):
        if self._raises is not None:
            raise self._raises
        return list(self._entities)


# ---------------------------------------------------------------------------
# Task 1: new named error codes.
# ---------------------------------------------------------------------------


def test_new_lifecycle_codes_are_self_named():
    assert DEPENDENCY_CYCLE == "DEPENDENCY_CYCLE"
    assert ENTITY_SET_TOO_LARGE == "ENTITY_SET_TOO_LARGE"


def test_entity_source_unavailable_is_self_named():
    assert ENTITY_SOURCE_UNAVAILABLE == "ENTITY_SOURCE_UNAVAILABLE"


def test_dependency_cycle_renders_code_message_and_exit_2():
    err = LifecycleError(DEPENDENCY_CYCLE, "a,b")
    assert str(err) == "DEPENDENCY_CYCLE:a,b"
    assert err.exit_code == 2


def test_entity_set_too_large_renders_code_message_and_exit_2():
    err = LifecycleError(ENTITY_SET_TOO_LARGE, "10001")
    assert str(err) == "ENTITY_SET_TOO_LARGE:10001"
    assert err.exit_code == 2


def test_entity_source_unavailable_renders_code_message_and_exit_2():
    err = BackendError(ENTITY_SOURCE_UNAVAILABLE, "fake")
    assert str(err) == "ENTITY_SOURCE_UNAVAILABLE:fake"
    assert err.exit_code == 2


def test_new_codes_listed_in_exports():
    import backends.errors as berr
    import lifecycle_errors as lerr

    assert "DEPENDENCY_CYCLE" in lerr.__all__
    assert "ENTITY_SET_TOO_LARGE" in lerr.__all__
    # backends/errors has no __all__; assert attribute presence symmetric with the sink code.
    assert hasattr(berr, "ENTITY_SOURCE_UNAVAILABLE")
    assert hasattr(berr, "STATUS_SINK_UNAVAILABLE")


# ---------------------------------------------------------------------------
# Task 2: load_entities + the EntitySource-unavailable wrap.
# ---------------------------------------------------------------------------


def test_load_entities_returns_records():
    recs = [EntityRecord(id="ingestion_pipeline:a", entity_type="ingestion_pipeline")]
    src = _FakeSource(entities=recs)
    assert dg.load_entities(src) == recs


def test_load_entities_wraps_backend_failure_as_unavailable():
    src = _FakeSource(raises=RuntimeError("connection refused"))
    with pytest.raises(BackendError) as ei:
        dg.load_entities(src)
    assert ei.value.code == ENTITY_SOURCE_UNAVAILABLE
    assert ei.value.exit_code == 2
    # The raw exception text/message is never echoed verbatim (bounded; principle 4/6).
    assert "connection refused" not in str(ei.value)


def test_load_entities_passes_through_backend_error():
    # A BackendError raised by the source is surfaced as ENTITY_SOURCE_UNAVAILABLE too
    # (the cross-entity layer's single named code for an unreadable source).
    src = _FakeSource(raises=BackendError("INVALID_STATE", "x"))
    with pytest.raises(BackendError) as ei:
        dg.load_entities(src)
    assert ei.value.code == ENTITY_SOURCE_UNAVAILABLE


# ---------------------------------------------------------------------------
# Task 2: entity-count guard (runs before any edge build).
# ---------------------------------------------------------------------------


def test_check_entity_cap_noop_at_or_below_cap():
    ents = [EntityRecord(id=f"ingestion_pipeline:e{i}", entity_type="ingestion_pipeline") for i in range(5)]
    assert dg.check_entity_cap(ents, cap=5) is None


def test_check_entity_cap_raises_over_cap():
    ents = [EntityRecord(id=f"ingestion_pipeline:e{i}", entity_type="ingestion_pipeline") for i in range(6)]
    with pytest.raises(LifecycleError) as ei:
        dg.check_entity_cap(ents, cap=5)
    assert ei.value.code == ENTITY_SET_TOO_LARGE
    assert ei.value.message == "6"
    assert ei.value.exit_code == 2


def test_default_entity_cap_is_10000():
    assert dg.DEFAULT_ENTITY_CAP == 10000


# ---------------------------------------------------------------------------
# Task 2: edge derivation ({from: downstream, to: upstream}, deduped).
# ---------------------------------------------------------------------------


def test_derive_edges_from_to_shape():
    ents = [
        EntityRecord(
            id="transformation_pipeline:order_summary",
            entity_type="transformation_pipeline",
            upstreams=["ingestion_pipeline:orders", "ingestion_pipeline:customers"],
        ),
        EntityRecord(id="ingestion_pipeline:orders", entity_type="ingestion_pipeline"),
        EntityRecord(id="ingestion_pipeline:customers", entity_type="ingestion_pipeline"),
    ]
    edges = set(dg.derive_edges(ents))
    assert edges == {
        DependencyEdge(from_="transformation_pipeline:order_summary", to="ingestion_pipeline:orders"),
        DependencyEdge(from_="transformation_pipeline:order_summary", to="ingestion_pipeline:customers"),
    }


def test_derive_edges_dedupes_repeated_upstream():
    ents = [
        EntityRecord(
            id="transformation_pipeline:s",
            entity_type="transformation_pipeline",
            upstreams=["ingestion_pipeline:a", "ingestion_pipeline:a"],
        ),
    ]
    edges = list(dg.derive_edges(ents))
    assert edges == [DependencyEdge(from_="transformation_pipeline:s", to="ingestion_pipeline:a")]


# ---------------------------------------------------------------------------
# Task 2: cycle detection with a bounded member list.
# ---------------------------------------------------------------------------


def test_detect_cycle_acyclic_is_noop():
    edges = [
        DependencyEdge(from_="transformation_pipeline:s", to="ingestion_pipeline:a"),
        DependencyEdge(from_="ingestion_pipeline:a", to="ingestion_pipeline:b"),
    ]
    assert dg.detect_cycle(edges) is None


def test_detect_cycle_self_loop():
    edges = [DependencyEdge(from_="ingestion_pipeline:a", to="ingestion_pipeline:a")]
    with pytest.raises(LifecycleError) as ei:
        dg.detect_cycle(edges)
    assert ei.value.code == DEPENDENCY_CYCLE
    assert ei.value.exit_code == 2
    assert "ingestion_pipeline:a" in ei.value.message


def test_detect_cycle_two_cycle():
    edges = [
        DependencyEdge(from_="ingestion_pipeline:a", to="ingestion_pipeline:b"),
        DependencyEdge(from_="ingestion_pipeline:b", to="ingestion_pipeline:a"),
    ]
    with pytest.raises(LifecycleError) as ei:
        dg.detect_cycle(edges)
    assert ei.value.code == DEPENDENCY_CYCLE


def test_detect_cycle_bounds_members_to_10_with_suffix():
    # A 15-node ring: a0 -> a1 -> ... -> a14 -> a0. The reported member list is
    # bounded to <=10 ids and carries a "+N more" suffix.
    n = 15
    edges = [
        DependencyEdge(from_=f"ingestion_pipeline:a{i}", to=f"ingestion_pipeline:a{(i + 1) % n}")
        for i in range(n)
    ]
    with pytest.raises(LifecycleError) as ei:
        dg.detect_cycle(edges)
    msg = ei.value.message
    assert "+" in msg and "more" in msg
    # Count the listed ids (comma-separated, excluding the "+N more" token).
    listed = [p for p in msg.split(",") if "more" not in p and p.strip()]
    assert len(listed) <= 10


# ---------------------------------------------------------------------------
# Task 2: ordered-phase comparator.
# ---------------------------------------------------------------------------


def test_phase_index_lookup(tmp_path):
    contract = _make_contract(tmp_path)
    assert dg.phase_index(contract, "ingestion_pipeline", "ENUMERATE") == 0
    assert dg.phase_index(contract, "ingestion_pipeline", "VERIFY") == 2
    assert dg.phase_index(contract, "ingestion_pipeline", "P_UNKNOWN") == -1
    assert dg.phase_index(contract, "ingestion_pipeline", "NOPE") is None


def test_phase_reached_at_least(tmp_path):
    contract = _make_contract(tmp_path)
    et = "ingestion_pipeline"
    # VERIFY reached when current >= VERIFY.
    assert dg.phase_reached_at_least(contract, et, "VERIFY", "VERIFY") is True
    assert dg.phase_reached_at_least(contract, et, "LOAD", "VERIFY") is False
    # P_UNKNOWN (no events) never reaches a real gate.
    assert dg.phase_reached_at_least(contract, et, "P_UNKNOWN", "VERIFY") is False
    # An unknown required phase for the type → treat as not-reached.
    assert dg.phase_reached_at_least(contract, et, "VERIFY", "NOPE") is False
