"""Unit tests for the beads adapter: the ``br`` invoker seam, the mapping,
validation / flag-injection guard, idempotency, and runtime-unavailable
behavior.

These run entirely against the in-memory ``FakeBr`` invoker — no real ``br`` is
required (the optional real-``br`` smoke test lives in
``test_conformance_beads.py`` and is ``skipif``-guarded).
"""

from __future__ import annotations

import subprocess

import pytest

from ..errors import (
    BACKEND_PROJECTION_ERROR,
    INVALID_ENTITY_ID,
    INVALID_STATE,
    STATUS_SINK_UNAVAILABLE,
    BackendError,
)
from ..types import DependencyEdge, EntityRecord
from .fake_br import FakeBr

from ..beads import BeadsBackend, default_br_invoker  # noqa: E402


# -- Task 1: the invoker seam ---------------------------------------------


def test_default_invoker_uses_argv_list_and_shell_false(monkeypatch):
    captured = {}

    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs

        class _P:
            returncode = 0
            stdout = "ok"
            stderr = ""

        return _P()

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = default_br_invoker(["epic", "list"])

    assert isinstance(captured["argv"], list)
    assert captured["argv"][0] == "br"
    assert captured["argv"] == ["br", "epic", "list"]
    assert captured["kwargs"].get("shell") is False
    assert result.returncode == 0
    assert result.stdout == "ok"


def test_missing_br_maps_to_status_sink_unavailable(monkeypatch):
    def fake_run(argv, **kwargs):
        raise FileNotFoundError("br not found")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(BackendError) as exc:
        default_br_invoker(["epic", "list"])
    assert exc.value.code == STATUS_SINK_UNAVAILABLE
    assert exc.value.exit_code == 2


def test_nonzero_br_exit_maps_to_projection_error_bounded(monkeypatch):
    long_noisy = "secret-token-aaaa " + ("x" * 400) + "\nstack\nframe"

    def fake_run(argv, **kwargs):
        class _P:
            returncode = 1
            stdout = ""
            stderr = long_noisy

        return _P()

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(BackendError) as exc:
        default_br_invoker(["epic", "add", "model:x"])
    assert exc.value.code == BACKEND_PROJECTION_ERROR
    # Bounded to 128 chars, single line (no embedded newline / raw stack dump).
    assert len(exc.value.message) <= 128
    assert "\n" not in exc.value.message


def test_backend_runtime_unavailable_when_br_missing(monkeypatch):
    # When the adapter is selected but the default invoker can't find br, an
    # adapter call surfaces STATUS_SINK_UNAVAILABLE (never a silent skip).
    def fake_run(argv, **kwargs):
        raise FileNotFoundError("br not found")

    monkeypatch.setattr(subprocess, "run", fake_run)
    be = BeadsBackend()  # default real invoker
    with pytest.raises(BackendError) as exc:
        be.list_entities()
    assert exc.value.code == STATUS_SINK_UNAVAILABLE


def test_fake_br_invoker_mutates_in_memory_state():
    import json
    fake = FakeBr()
    eid = fake(["create", "model:stg_orders", "--type", "epic",
                "--labels", "entity-type:model", "--silent"]).stdout
    assert eid
    # list --type epic --json returns the epic with its labels
    issues = json.loads(fake(["list", "--type", "epic", "--json"]).stdout)["issues"]
    epic = next(i for i in issues if i["title"] == "model:stg_orders")
    assert "entity-type:model" in epic["labels"]
    # label add reflects in a per-id list
    fake(["label", "add", eid, "phase:MODEL"])
    one = json.loads(fake(["list", "--id", eid, "--json"]).stdout)["issues"][0]
    assert "phase:MODEL" in one["labels"]
    # dep add/remove + per-id list round-trips
    e2 = fake(["create", "model:stg_x", "--type", "epic", "--silent"]).stdout
    fake(["dep", "add", eid, e2])
    deps = json.loads(fake(["dep", "list", eid, "--json"]).stdout)
    assert {"issue_id": eid, "depends_on_id": e2} in deps
    fake(["dep", "remove", eid, e2])
    assert json.loads(fake(["dep", "list", eid, "--json"]).stdout) == []


# -- Task 4: EntityRegistrar over beads -----------------------------------


def test_register_entities_creates_one_epic_per_entity():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    res = be.register_entities([
        EntityRecord(id="model:stg_orders", entity_type="model"),
        EntityRecord(id="model:order_summary", entity_type="model"),
    ])
    assert set(res.created) == {"model:stg_orders", "model:order_summary"}
    assert len(fake.epics) == 2
    for title in ("model:stg_orders", "model:order_summary"):
        assert "entity-type:model" in fake.epics[title]["labels"]


def test_register_entities_dedupes_by_title_label():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    recs = [EntityRecord(id="model:stg_orders", entity_type="model")]
    be.register_entities(recs)
    res2 = be.register_entities(recs)
    assert res2.created == []
    assert res2.unchanged == ["model:stg_orders"]
    assert len(fake.epics) == 1  # no duplicate epic


def test_create_edges_downstream_to_upstream_and_dedupe():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    edge = DependencyEdge(from_="model:order_summary", to="model:stg_orders")
    first = be.create_edges([edge])
    assert first.created == [edge]
    second = be.create_edges([edge])
    assert second.created == []
    assert second.unchanged == [edge]
    assert len(fake.deps) == 1


def test_flag_injection_id_rejected_before_any_invoker_call():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    with pytest.raises(BackendError) as exc:
        be.register_entities([EntityRecord(id="--flag", entity_type="model")])
    assert exc.value.code == INVALID_ENTITY_ID
    assert fake.call_log == []  # nothing reached the invoker


def test_flag_injection_upstream_rejected_before_any_invoker_call():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    with pytest.raises(BackendError) as exc:
        be.create_edges([DependencyEdge(from_="model:order_summary", to="--oops")])
    assert exc.value.code == INVALID_ENTITY_ID
    assert fake.call_log == []


# -- Task 3: StatusSink over beads ----------------------------------------


def test_upsert_status_sets_and_replaces_labels_idempotently():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    be.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
    be.upsert_status("model:stg_orders", "translate", "in-progress")
    labels = fake.epics["model:stg_orders"]["labels"]
    assert "phase:translate" in labels
    assert "phase-state:in-progress" in labels

    # Re-call with a NEW phase replaces the old phase label (not accumulated).
    be.upsert_status("model:stg_orders", "validate", "done")
    labels = fake.epics["model:stg_orders"]["labels"]
    assert "phase:validate" in labels and "phase:translate" not in labels
    assert "phase-state:done" in labels and "phase-state:in-progress" not in labels

    # Unchanged re-call mutates nothing (read-back queries are allowed; no
    # label add/remove mutation is issued).
    calls_before = len(fake.call_log)
    be.upsert_status("model:stg_orders", "validate", "done")
    mutations = [
        c for c in fake.call_log[calls_before:]
        if c[:2] in (["label", "add"], ["label", "remove"])
    ]
    assert mutations == []  # no label op issued


def test_upsert_status_rejects_state_outside_enum():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    be.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
    with pytest.raises(BackendError) as exc:
        be.upsert_status("model:stg_orders", "translate", "bogus")
    assert exc.value.code == INVALID_STATE
    assert exc.value.exit_code == 2


def test_upsert_status_rejects_flag_like_phase():
    # SEC: `phase` is a label value spliced into the `phase:<phase>` label that
    # is reconciled into the `br` argv. The spec (AC) requires all label values
    # validated BEFORE argv — blocking flag-injection like a value beginning with
    # `--`, even under shell=False. `state`/`reason` are enum-validated; `phase`
    # (contract-defined, not a closed enum) must be charset-validated.
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    be.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
    calls_before = len(fake.call_log)
    with pytest.raises(BackendError) as exc:
        be.upsert_status("model:stg_orders", "--force", "done")
    assert exc.value.code == INVALID_STATE
    assert exc.value.exit_code == 2
    # No unvalidated string reached the invoker as a label mutation.
    mutations = [
        c for c in fake.call_log[calls_before:]
        if c[:2] in (["label", "add"], ["label", "remove"])
    ]
    assert mutations == []


def test_upsert_status_rejects_unsafe_phase_charset():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    be.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
    for bad in ("phase with spaces", "a;b", "", "x\ty", "-leading-dash"):
        with pytest.raises(BackendError) as exc:
            be.upsert_status("model:stg_orders", bad, "done")
        assert exc.value.code == INVALID_STATE


def test_upsert_status_accepts_uppercase_contract_phase():
    # Real contract phase names are uppercase (ENUMERATE/LOAD/GENERATE/...); the
    # guard must accept them (and lowercase) — only unsafe tokens are rejected.
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    be.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
    be.upsert_status("model:stg_orders", "GENERATE", "done")
    assert "phase:GENERATE" in fake.epics["model:stg_orders"]["labels"]


def test_set_blocked_reason_enumerated_and_rejection_and_clear():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    be.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
    be.upsert_status("model:stg_orders", "translate", "blocked")
    be.set_blocked_reason("model:stg_orders", "upstream-not-ready")
    assert "blocked-reason:upstream-not-ready" in fake.epics["model:stg_orders"]["labels"]

    with pytest.raises(BackendError) as exc:
        be.set_blocked_reason("model:stg_orders", "not-a-reason")
    assert exc.value.code == INVALID_STATE

    # Leaving the blocked state clears the stale blocked-reason label.
    be.upsert_status("model:stg_orders", "translate", "done")
    labels = fake.epics["model:stg_orders"]["labels"]
    assert not any(label.startswith("blocked-reason:") for label in labels)


def test_sync_edges_converges_add_remove_no_duplicates():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    e1 = DependencyEdge(from_="model:order_summary", to="model:stg_orders")
    e2 = DependencyEdge(from_="model:order_summary", to="model:stg_customers")
    e3 = DependencyEdge(from_="model:order_summary", to="model:stg_products")
    be.create_edges([e1, e2])
    be.sync_edges([e1, e3])  # drop e2, add e3
    listed = {r.id: r for r in be.list_entities()}["model:order_summary"]
    assert set(listed.upstreams) == {"model:stg_orders", "model:stg_products"}

    # Re-sync to the same set is a no-op.
    calls_before = len(fake.call_log)
    be.sync_edges([e1, e3])
    # Only read-back queries may run; no dep add/remove mutations.
    mutations = [
        c for c in fake.call_log[calls_before:]
        if c[:2] in (["dep", "add"], ["dep", "remove"])
    ]
    assert mutations == []


# -- Task 2: EntitySource over beads --------------------------------------


def test_list_entities_reconstructs_records_and_excludes_non_keyed():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    be.register_entities([
        EntityRecord(id="model:stg_orders", entity_type="model"),
        EntityRecord(id="model:order_summary", entity_type="model"),
    ])
    be.create_edges([
        DependencyEdge(from_="model:order_summary", to="model:stg_orders"),
    ])
    be.upsert_status("model:order_summary", "translate", "done")

    # A non-migration epic (no <type>:<slug> key) must be excluded.
    fake(["epic", "add", "Sprint backlog"])

    records = {r.id: r for r in be.list_entities()}
    assert set(records) == {"model:stg_orders", "model:order_summary"}
    summary = records["model:order_summary"]
    assert summary.entity_type == "model"
    assert summary.upstreams == ["model:stg_orders"]
    assert summary.phase_status == "translate"
    assert summary.state == "done"


# -- metadata round-trip (entity-metadata-field spec) ---------------------

def test_beads_round_trips_metadata():
    be = BeadsBackend(invoker=FakeBr())
    md = {"migration_class": "scd2", "nested": {"k": [1, 2]}}
    be.register_entities([
        EntityRecord(id="model:o", entity_type="model", metadata=md),
    ])
    rec = {r.id: r for r in be.list_entities()}["model:o"]
    assert rec.metadata == md


def test_beads_empty_metadata_round_trips_as_empty():
    be = BeadsBackend(invoker=FakeBr())
    be.register_entities([EntityRecord(id="model:o", entity_type="model")])
    rec = {r.id: r for r in be.list_entities()}["model:o"]
    assert rec.metadata == {}


def test_beads_rejects_non_serializable_metadata_before_argv():
    fake = FakeBr()
    be = BeadsBackend(invoker=fake)
    with pytest.raises(BackendError) as exc:
        be.register_entities([
            EntityRecord(id="model:o", entity_type="model", metadata={"bad": object()}),
        ])
    from ..errors import INVALID_METADATA

    assert exc.value.code == INVALID_METADATA
    assert "bad" in exc.value.message
    # Nothing reached the invoker — the bag is validated before any br write.
    assert fake.call_log == []
