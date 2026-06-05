"""Path-safety guard unit tests.

Covers the spec Behaviors for ``PATH_ESCAPE``: reject ``..`` components, absolute
escapes, and symlink escapes before any read; accept in-root descendants; and the
bounded-echo helper (<=128 chars, printable-only).
"""

import os

import pytest

from path_safety import safe_resolve, PathEscape


def test_rejects_dotdot_component(tmp_path):
    root = tmp_path
    with pytest.raises(PathEscape) as e:
        safe_resolve(root, "sub/../../etc/passwd")
    assert str(e.value).startswith("PATH_ESCAPE:")


def test_rejects_absolute_outside_root(tmp_path):
    with pytest.raises(PathEscape):
        safe_resolve(tmp_path, "/etc/passwd")


def test_rejects_symlink_escape(tmp_path):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("x")
    link = tmp_path / "link.txt"
    os.symlink(outside, link)
    with pytest.raises(PathEscape):
        safe_resolve(tmp_path, "link.txt")


def test_accepts_in_root_descendant(tmp_path):
    f = tmp_path / "ok.txt"
    f.write_text("x")
    assert safe_resolve(tmp_path, "ok.txt") == f.resolve()


def test_error_value_is_bounded_and_printable():
    # echoed value capped at 128 chars, non-printables stripped
    from phase_contract_errors import bound_echo

    assert len(bound_echo("a" * 500)) <= 128
    assert "\x00" not in bound_echo("a\x00b")


def test_pathescape_is_contracterror_with_code_and_exit_two():
    from phase_contract_errors import ContractError, PATH_ESCAPE

    err = PathEscape(PATH_ESCAPE, "sub/../x")
    assert isinstance(err, ContractError)
    assert err.code == PATH_ESCAPE
    assert err.exit_code == 2


def test_absolute_path_inside_root_is_accepted(tmp_path):
    f = tmp_path / "abs.txt"
    f.write_text("x")
    assert safe_resolve(tmp_path, str(f)) == f.resolve()


def test_nested_descendant_accepted(tmp_path):
    sub = tmp_path / "a" / "b"
    sub.mkdir(parents=True)
    f = sub / "c.txt"
    f.write_text("x")
    assert safe_resolve(tmp_path, "a/b/c.txt") == f.resolve()
