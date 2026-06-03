"""Tests for resolve_backend resolution and the UNKNOWN_BACKEND guard."""

import pytest

from backends import errors
from backends.factory import resolve_backend
from backends.fake import FakeBackend
from backends.roles import BackendAdapter


def test_resolve_fake_returns_fakebackend_satisfying_protocol():
    adapter = resolve_backend({"backend": "fake"})
    assert isinstance(adapter, FakeBackend)
    assert isinstance(adapter, BackendAdapter)


def test_unknown_backend_raises_named_error_exit_2():
    with pytest.raises(errors.BackendError) as excinfo:
        resolve_backend({"backend": "duckdb"})
    assert excinfo.value.code == errors.UNKNOWN_BACKEND
    assert str(excinfo.value) == "UNKNOWN_BACKEND:duckdb"
    assert excinfo.value.exit_code == 2


def test_missing_backend_key_raises_unknown_backend():
    with pytest.raises(errors.BackendError) as excinfo:
        resolve_backend({})
    assert excinfo.value.code == errors.UNKNOWN_BACKEND


@pytest.mark.parametrize("name", ["adev-native", "beads"])
def test_deferred_backends_are_recognized_not_unknown(name):
    # adev-native / beads are valid registry keys; resolution may raise
    # NotImplementedError until those adapters land, but MUST NOT be UNKNOWN_BACKEND.
    with pytest.raises(NotImplementedError):
        resolve_backend({"backend": name})


def test_backend_config_typeddict_importable():
    # BackendConfig is exposed as the config shape (at least `backend`).
    from backends.factory import BackendConfig  # noqa: F401
