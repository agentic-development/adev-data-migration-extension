"""Reusable adapter-conformance suite.

``run_conformance(make_adapter)`` asserts the generic role contracts that EVERY
backend adapter must satisfy — register/list round-trip, entity + edge dedupe,
``sync_edges`` convergence, ``upsert_status`` idempotency, ``set_blocked_reason``
enumerated-code acceptance + ``INVALID_STATE`` rejection, and ``INVALID_ENTITY_ID``
on malformed ids. It is adapter-agnostic: it touches only the role interfaces and
``list_entities`` for observation — no fake-specific assumptions (the fake's
``call_log`` is NOT asserted here).

``make_adapter`` is a zero-arg callable returning a fresh adapter instance, so the
suite gets isolated state per contract check.

The adev-native and beads specs import and call ``run_conformance`` with their own
factory. A failing contract raises ``AssertionError``; a missing error raises too.
"""

from __future__ import annotations

from typing import Callable

from .errors import INVALID_ENTITY_ID, INVALID_STATE, BackendError
from .roles import BackendAdapter
from .types import DependencyEdge, EntityRecord

MakeAdapter = Callable[[], BackendAdapter]


def _ids(records):
    return {r.id for r in records}


def _by_id(records):
    return {r.id: r for r in records}


def _check_register_list_round_trip(make_adapter: MakeAdapter) -> None:
    a = make_adapter()
    # order_summary carries an opaque metadata bag (incl. a nested value) so every
    # adapter's register->list round-trip is asserted to preserve it losslessly.
    summary_md = {"migration_class": "scd2", "nested": {"k": [1, 2]}}
    a.register_entities([
        EntityRecord(id="model:stg_orders", entity_type="model"),
        EntityRecord(
            id="model:order_summary",
            entity_type="model",
            upstreams=["model:stg_orders"],
            metadata=summary_md,
        ),
    ])
    listed = _by_id(a.list_entities())
    assert set(listed) == {"model:stg_orders", "model:order_summary"}
    assert listed["model:order_summary"].upstreams == ["model:stg_orders"]
    assert listed["model:order_summary"].metadata == summary_md
    # An entity registered without a bag round-trips as {} (back-compat).
    assert listed["model:stg_orders"].metadata == {}


def _check_entity_dedupe(make_adapter: MakeAdapter) -> None:
    a = make_adapter()
    rec = EntityRecord(id="model:stg_orders", entity_type="model")
    first = a.register_entities([rec])
    assert first.created == ["model:stg_orders"]
    second = a.register_entities([rec])
    assert second.created == []
    assert second.unchanged == ["model:stg_orders"]
    assert len(a.list_entities()) == 1


def _check_edge_dedupe(make_adapter: MakeAdapter) -> None:
    a = make_adapter()
    edge = DependencyEdge(from_="model:order_summary", to="model:stg_orders")
    first = a.create_edges([edge])
    assert first.created == [edge]
    second = a.create_edges([edge])
    assert second.created == []
    assert second.unchanged == [edge]


def _check_sync_edges_convergence(make_adapter: MakeAdapter) -> None:
    a = make_adapter()
    e1 = DependencyEdge(from_="model:order_summary", to="model:stg_orders")
    e2 = DependencyEdge(from_="model:order_summary", to="model:stg_customers")
    e3 = DependencyEdge(from_="model:order_summary", to="model:stg_products")
    a.create_edges([e1, e2])
    a.sync_edges([e1, e3])
    # Observe convergence via re-registration semantics: re-creating e1 and e3 is
    # a no-op (present); re-creating e2 is a fresh create (it was removed as stale).
    res = a.create_edges([e1, e2, e3])
    assert e2 in res.created  # e2 was removed by sync -> re-created now
    assert e1 in res.unchanged and e3 in res.unchanged


def _check_upsert_status_idempotency(make_adapter: MakeAdapter) -> None:
    a = make_adapter()
    a.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
    a.upsert_status("model:stg_orders", "translate", "done")
    a.upsert_status("model:stg_orders", "translate", "done")
    rec = _by_id(a.list_entities())["model:stg_orders"]
    assert rec.phase_status == "translate"
    assert rec.state == "done"


def _check_blocked_reason_enumeration(make_adapter: MakeAdapter) -> None:
    a = make_adapter()
    a.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
    a.upsert_status("model:stg_orders", "translate", "blocked")
    a.set_blocked_reason("model:stg_orders", "upstream-not-ready")
    rec = _by_id(a.list_entities())["model:stg_orders"]
    assert rec.blocked_reason == "upstream-not-ready"

    raised = None
    try:
        a.set_blocked_reason("model:stg_orders", "not-a-reason")
    except BackendError as exc:
        raised = exc
    assert raised is not None, "non-enumerated reason must raise"
    assert raised.code == INVALID_STATE
    assert raised.exit_code == 2


def _check_invalid_state_rejected(make_adapter: MakeAdapter) -> None:
    a = make_adapter()
    a.register_entities([EntityRecord(id="model:stg_orders", entity_type="model")])
    raised = None
    try:
        a.upsert_status("model:stg_orders", "translate", "bogus")
    except BackendError as exc:
        raised = exc
    assert raised is not None, "state outside the enum must raise"
    assert raised.code == INVALID_STATE
    assert raised.exit_code == 2


def _check_invalid_entity_id(make_adapter: MakeAdapter) -> None:
    a = make_adapter()
    raised = None
    try:
        a.register_entities([EntityRecord(id="BadId", entity_type="model")])
    except BackendError as exc:
        raised = exc
    assert raised is not None, "malformed entity id must raise"
    assert raised.code == INVALID_ENTITY_ID
    assert raised.exit_code == 2


# Ordered list of generic contract checks. Sibling adapters reuse this directly.
CONFORMANCE_CHECKS = (
    _check_register_list_round_trip,
    _check_entity_dedupe,
    _check_edge_dedupe,
    _check_sync_edges_convergence,
    _check_upsert_status_idempotency,
    _check_blocked_reason_enumeration,
    _check_invalid_state_rejected,
    _check_invalid_entity_id,
)


def run_conformance(make_adapter: MakeAdapter) -> None:
    """Run every generic role-contract check against adapters from ``make_adapter``.

    Raises ``AssertionError`` (or ``BackendError`` if an expected guard does not
    fire) on the first contract violation. Returns ``None`` when all checks pass.
    """

    assert callable(make_adapter), "make_adapter must be a zero-arg callable"
    # Sanity: the produced adapter satisfies the aggregate role protocol.
    assert isinstance(make_adapter(), BackendAdapter)
    for check in CONFORMANCE_CHECKS:
        check(make_adapter)
