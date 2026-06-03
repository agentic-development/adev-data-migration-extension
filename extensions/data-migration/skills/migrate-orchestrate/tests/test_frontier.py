"""Task 1: frontier-read + dispatch-set computation tests.

``compute_dispatch_set`` is a pure function over already-fetched engine CLI
outputs (the prose calls ``phase_ready`` / ``phase_blocked`` /
``dependency_graph`` and passes their parsed JSON in). It returns the
dispatchable ``(entity, next_phase)`` tuples for a *fresh* frontier:

* the frontier is the single source of truth — no cached carry-over;
* blocked tuples are excluded;
* tuples whose graph-upstream is unsatisfied are excluded;
* the returned set is capped at ``max_parallel``;
* an empty frontier yields an empty set.
"""

from __future__ import annotations

import orchestrate


def _tuple_set(units):
    return {(u.entity, u.next_phase) for u in units}


def test_empty_frontier_yields_empty_set():
    out = orchestrate.compute_dispatch_set(
        frontier=[],
        blocked={},
        in_flight=set(),
        max_parallel=8,
        dependency_graph={},
    )
    assert out == []


def test_frontier_is_single_source_of_truth_no_carryover():
    # A fresh frontier with exactly one tuple — the helper must derive the
    # dispatch set purely from this input (no hidden/cached prior frontier).
    frontier = [{"entity": "ingestion_pipeline:stg_a", "next_phase": "ENUMERATE"}]
    out = orchestrate.compute_dispatch_set(
        frontier=frontier,
        blocked={},
        in_flight=set(),
        max_parallel=8,
        dependency_graph={},
    )
    assert _tuple_set(out) == {("ingestion_pipeline:stg_a", "ENUMERATE")}


def test_blocked_tuples_excluded():
    frontier = [
        {"entity": "ingestion_pipeline:stg_a", "next_phase": "ENUMERATE"},
        {"entity": "ingestion_pipeline:stg_b", "next_phase": "ENUMERATE"},
    ]
    # phase_blocked-shaped: stg_b is blocked (no_driver / upstream_not_ready).
    blocked = {
        "no_driver": [{"entity": "ingestion_pipeline:stg_b", "next_phase": "ENUMERATE"}],
        "upstream_not_ready": [],
        "dangling_upstreams": [],
    }
    out = orchestrate.compute_dispatch_set(
        frontier=frontier,
        blocked=blocked,
        in_flight=set(),
        max_parallel=8,
        dependency_graph={},
    )
    assert _tuple_set(out) == {("ingestion_pipeline:stg_a", "ENUMERATE")}


def test_unsatisfied_upstream_excluded():
    # order_summary depends on stg_a; stg_a is not yet satisfied (it is itself
    # on the frontier this turn), so order_summary must not dispatch yet.
    frontier = [
        {"entity": "transformation_pipeline:stg_a", "next_phase": "MODEL"},
        {"entity": "transformation_pipeline:order_summary", "next_phase": "MODEL"},
    ]
    dependency_graph = {
        "transformation_pipeline:order_summary": ["transformation_pipeline:stg_a"],
        "transformation_pipeline:stg_a": [],
    }
    out = orchestrate.compute_dispatch_set(
        frontier=frontier,
        blocked={},
        in_flight=set(),
        max_parallel=8,
        dependency_graph=dependency_graph,
        satisfied=set(),  # nothing satisfied yet
    )
    assert _tuple_set(out) == {("transformation_pipeline:stg_a", "MODEL")}


def test_satisfied_upstream_allows_dispatch():
    frontier = [
        {"entity": "transformation_pipeline:order_summary", "next_phase": "MODEL"},
    ]
    dependency_graph = {
        "transformation_pipeline:order_summary": ["transformation_pipeline:stg_a"],
    }
    out = orchestrate.compute_dispatch_set(
        frontier=frontier,
        blocked={},
        in_flight=set(),
        max_parallel=8,
        dependency_graph=dependency_graph,
        satisfied={"transformation_pipeline:stg_a"},
    )
    assert _tuple_set(out) == {("transformation_pipeline:order_summary", "MODEL")}


def test_max_parallel_caps_returned_set():
    frontier = [
        {"entity": f"ingestion_pipeline:stg_{i}", "next_phase": "ENUMERATE"}
        for i in range(5)
    ]
    out = orchestrate.compute_dispatch_set(
        frontier=frontier,
        blocked={},
        in_flight=set(),
        max_parallel=2,
        dependency_graph={},
    )
    assert len(out) == 2
    # Deterministic: the cap keeps the stable-sorted head.
    assert _tuple_set(out) == {
        ("ingestion_pipeline:stg_0", "ENUMERATE"),
        ("ingestion_pipeline:stg_1", "ENUMERATE"),
    }


def test_in_flight_excluded_and_counts_against_cap():
    # A unit already dispatched this turn (in_flight) is not re-emitted, and it
    # consumes a parallelism slot.
    frontier = [
        {"entity": "ingestion_pipeline:stg_a", "next_phase": "ENUMERATE"},
        {"entity": "ingestion_pipeline:stg_b", "next_phase": "ENUMERATE"},
    ]
    out = orchestrate.compute_dispatch_set(
        frontier=frontier,
        blocked={},
        in_flight={("ingestion_pipeline:stg_a", "ENUMERATE")},
        max_parallel=2,
        dependency_graph={},
    )
    # stg_a is in flight (excluded, but occupies one of the 2 slots) -> only
    # stg_b remains and there is one free slot for it.
    assert _tuple_set(out) == {("ingestion_pipeline:stg_b", "ENUMERATE")}
