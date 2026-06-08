"""Real-``br`` integration test for the beads adapter.

The unit tests run the adapter against the in-memory ``FakeBr``; this test runs
it against the **actual ``br`` CLI** in a throwaway beads workspace. It is the
safety net that catches ``FakeBr`` drifting from the real tool — the exact gap
that let the adapter ship calling commands (``br epic list`` / ``br epic add``)
that never existed in beads_rust.

Skipped when ``br`` is not on PATH (so CI without beads stays green).
"""

from __future__ import annotations

import shutil
import subprocess

import pytest

from ..beads import BeadsBackend
from ..types import EntityRecord

requires_br = pytest.mark.skipif(shutil.which("br") is None, reason="real `br` not on PATH")


@requires_br
def test_beads_adapter_roundtrips_against_real_br(tmp_path, monkeypatch):
    # A fresh beads workspace; `br` auto-discovers .beads/*.db from cwd.
    monkeypatch.chdir(tmp_path)
    subprocess.run(["br", "init"], check=True, capture_output=True, text=True)

    be = BeadsBackend()  # default real-`br` invoker (no fake)

    # register: two entities + one stg -> mart edge
    be.register_entities([
        EntityRecord(id="dbt_model:stg_a", entity_type="dbt_model", upstreams=[]),
        EntityRecord(id="dbt_model:mart", entity_type="dbt_model", upstreams=["dbt_model:stg_a"]),
    ])

    ents = {e.id: e for e in be.list_entities()}
    assert set(ents) == {"dbt_model:stg_a", "dbt_model:mart"}
    assert ents["dbt_model:stg_a"].entity_type == "dbt_model"
    assert ents["dbt_model:mart"].upstreams == ["dbt_model:stg_a"]

    # status round-trips through real `br` labels
    be.upsert_status("dbt_model:stg_a", "MODEL", "done")
    refreshed = {e.id: e for e in be.list_entities()}
    assert refreshed["dbt_model:stg_a"].phase_status == "MODEL"
    assert refreshed["dbt_model:stg_a"].state == "done"

    # idempotent re-register (dedupe by title) and edge convergence
    result = be.register_entities([
        EntityRecord(id="dbt_model:stg_a", entity_type="dbt_model", upstreams=[]),
    ])
    assert result.unchanged == ["dbt_model:stg_a"]
    # re-sync the same edge set is a no-op (already converged)
    from ..types import DependencyEdge
    be.sync_edges([DependencyEdge(from_="dbt_model:mart", to="dbt_model:stg_a")])
    assert {e.id: e for e in be.list_entities()}["dbt_model:mart"].upstreams == ["dbt_model:stg_a"]
