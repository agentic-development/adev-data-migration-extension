"""Shared path-safety guard for every engine CLI.

Constitution coding standard ("Path safety"): validate every path is a
project-root descendant; reject ``..`` components, absolute escapes, and unresolved
symlinks at dispatch time, **before** any filesystem read. The spec's ``PATH_ESCAPE``
Behavior is realized here.

Two surfaces:

* :func:`safe_resolve` — lexically reject ``..`` components and absolute escapes,
  then ``os.path.realpath`` the candidate and assert it stays under the resolved
  project root (``commonpath`` equality). Returns the resolved real path or raises
  :class:`PathEscape`. This screens a path before it is opened.
* :func:`safe_open` — open a resolved path without following the final symlink
  component (``O_NOFOLLOW`` on the leaf, fd-pinned). On a single-user local
  filesystem any residual TOCTOU window between resolve and open is an accepted,
  documented risk (per the spec).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import NoReturn

from phase_contract_errors import ContractError, PATH_ESCAPE, bound_echo


class PathEscape(ContractError):
    """A path argument that escapes the project root.

    Always carries code ``PATH_ESCAPE`` and exit code 2. The echoed path is bounded
    and printable-only via :func:`bound_echo`.
    """

    def __init__(self, code: str = PATH_ESCAPE, message: str = ""):
        super().__init__(code, bound_echo(message), exit_code=2)


def _raise(candidate: object) -> "NoReturn":
    raise PathEscape(PATH_ESCAPE, str(candidate))


def safe_resolve(project_root: os.PathLike | str, candidate: os.PathLike | str) -> Path:
    """Resolve ``candidate`` against ``project_root`` or raise :class:`PathEscape`.

    Rejects (before any read):

    * any ``..`` path component (lexical, even if it would resolve back inside);
    * an absolute path that resolves outside the project root;
    * a relative path that, once resolved (following symlinks), escapes the root.

    Returns the resolved real path (a :class:`pathlib.Path`) on success.
    """
    root_real = Path(os.path.realpath(project_root))

    cand_str = os.fspath(candidate)

    # Lexical rejection of ``..`` components, independent of OS resolution. This
    # blocks traversal attempts even when they would canonicalize back inside.
    parts = Path(cand_str).parts
    if any(part == os.pardir for part in parts):
        _raise(cand_str)

    cand_path = Path(cand_str)
    if cand_path.is_absolute():
        joined = cand_path
    else:
        joined = Path(project_root) / cand_path

    resolved = Path(os.path.realpath(joined))

    # Containment check: the resolved real path must be the root itself or a
    # descendant of it. ``commonpath`` raises ValueError across drives (Windows);
    # treat that as an escape.
    try:
        common = os.path.commonpath([str(root_real), str(resolved)])
    except ValueError:
        _raise(cand_str)

    if common != str(root_real):
        _raise(cand_str)

    return resolved


def safe_open(
    project_root: os.PathLike | str,
    candidate: os.PathLike | str,
    *,
    mode: str = "rb",
):
    """Open a project-root-contained path without following its final symlink.

    Resolves the path through :func:`safe_resolve` first (which also rejects a
    symlink whose target escapes the root), then opens the leaf with ``O_NOFOLLOW``
    so a final-component symlink cannot redirect the read. The fd is wrapped in a
    Python file object. Only read modes are supported (the loader is read-only).
    """
    if any(flag in mode for flag in ("w", "a", "x", "+")):
        raise ValueError("safe_open is read-only")

    resolved = safe_resolve(project_root, candidate)

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(resolved, flags)
    return os.fdopen(fd, mode)
