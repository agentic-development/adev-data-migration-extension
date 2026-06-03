"""Unit tests for the cross-entity dependency-graph layer.

Covers the new named error codes (Task 1), then the ``dependency_graph`` library
itself (Task 2): edge derivation, the entity-count guard, DFS cycle detection with
a bounded member list, and the ordered-phase comparator.
"""

from backends.errors import ENTITY_SOURCE_UNAVAILABLE, BackendError
from lifecycle_errors import DEPENDENCY_CYCLE, ENTITY_SET_TOO_LARGE, LifecycleError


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
