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


def test_beads_resolves_to_real_adapter():
    # beads is no longer deferred — it resolves to a real adapter (the default
    # real-br invoker), and is never UNKNOWN_BACKEND nor NotImplementedError.
    from backends.beads import BeadsBackend

    adapter = resolve_backend({"backend": "beads"})
    assert isinstance(adapter, BeadsBackend)
    assert isinstance(adapter, BackendAdapter)


def test_adev_native_resolves_to_real_adapter(tmp_path):
    # adev-native is no longer deferred — it resolves to a real adapter when a
    # project_root is supplied, and is never UNKNOWN_BACKEND.
    from backends.adev_native import AdevNativeBackend

    adapter = resolve_backend(
        {"backend": "adev-native", "project_root": str(tmp_path)}
    )
    assert isinstance(adapter, AdevNativeBackend)
    assert isinstance(adapter, BackendAdapter)


def test_adev_native_missing_project_root_is_named_error_not_unknown():
    # A missing project_root fails with a named BackendError (exit 2), NOT a
    # bare NotImplementedError, and is recognized (not UNKNOWN of a bad name).
    with pytest.raises(errors.BackendError) as excinfo:
        resolve_backend({"backend": "adev-native"})
    assert excinfo.value.exit_code == 2


def test_backend_config_typeddict_importable():
    # BackendConfig is exposed as the config shape (at least `backend`).
    from backends.factory import BackendConfig  # noqa: F401
