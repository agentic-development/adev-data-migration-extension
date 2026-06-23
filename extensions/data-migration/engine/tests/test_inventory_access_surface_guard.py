"""Build-failing access-surface guard: no out-of-module inventory store access.

The "single access surface" invariant (constitution Principle 3 / charter
Centralization quality attribute) is only structurally enforced if the inventory
store module is the *sole* code that opens/connects to ``inventory.db`` or
reads/parses ``inventory.jsonl``. This guard scans every engine and skills
``*.py`` source file and fails the build (naming the offending ``relpath:line:text``)
if any direct store access occurs outside an explicitly enumerated allowlist of
inventory store-module files.

Mirrors the source-text grep-guard pattern of ``test_inventory_graph_guard.py``:
a pure source-text scanner, an explicit allowlist, and a positive control that
proves the guard is not vacuous. The deliberate-violation fixtures are in-test
source *strings* fed to the per-source matcher, never real ``.py`` files in the
scanned tree, so they cannot pollute the real-tree scan.

Reported offenders use ``relpath:line:text`` (file + line) so a bypass attempt
fails visibly with actionable locations (Principle 6 — fail visibly).
"""

from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Source roots. ``Path(__file__).resolve().parent.parent`` is the engine root
# (mirrors how ``test_inventory_graph_guard.py`` resolves ``GRAPH_PY``); the
# skills tree is its sibling under ``extensions/data-migration/``.
# ---------------------------------------------------------------------------
_ENGINE_ROOT = Path(__file__).resolve().parent.parent
_SKILLS_ROOT = _ENGINE_ROOT.parent / "skills"
_INVENTORY_DIR = _ENGINE_ROOT / "inventory"

# The two store-artifact filename literals. A direct reference to either of
# these names, paired with an access token (below), is a direct store access.
_DB_NAME = "inventory.db"
_JSONL_NAME = "inventory.jsonl"

# Access tokens — the ways code actually opens/connects to / reads / parses a
# store artifact. The matcher requires BOTH a filename literal AND one of these
# tokens on the same line, so a bare docstring mention of "inventory.jsonl"
# (e.g. in ``record.py``) is NOT flagged — only an actual access is.
_ACCESS_TOKENS = (
    "sqlite3.connect",
    "open(",
    "read_text",
    "read_bytes",
    "json.load",  # covers json.load and json.loads
)

# ---------------------------------------------------------------------------
# Allowlist — enumerated EXPLICITLY as a literal tuple of file paths (NOT a
# glob/pattern), per the precondition. These are the only files permitted to
# touch the SQLite DB / raw JSONL directly.
# ---------------------------------------------------------------------------
_ALLOWLIST = (
    _INVENTORY_DIR / "store.py",
    _INVENTORY_DIR / "db.py",
    _INVENTORY_DIR / "jsonl_io.py",
)
_ALLOWLIST_RESOLVED = frozenset(p.resolve() for p in _ALLOWLIST)


def _scan_source(relpath: str, src: str) -> list[str]:
    """Return ``relpath:line:text`` for every direct store access in ``src``.

    A line is a violation when it references the ``inventory.db`` or
    ``inventory.jsonl`` filename literal AND carries an access token
    (``sqlite3.connect``, ``open(``, ``read_text``/``read_bytes``,
    ``json.load``) on the same line. This conservative two-condition match
    mirrors the spec's "opening/connecting to the DB path, or reading/parsing
    the JSONL directly" and avoids flagging bare docstring mentions.
    """
    offenders: list[str] = []
    for i, line in enumerate(src.splitlines()):
        has_literal = _DB_NAME in line or _JSONL_NAME in line
        if not has_literal:
            continue
        if any(tok in line for tok in _ACCESS_TOKENS):
            offenders.append(f"{relpath}:{i + 1}:{line.strip()}")
    return offenders


def _scan_file(path: Path) -> list[str]:
    """Scan a single ``.py`` file, reporting offenders relative to its source root."""
    try:
        rel = path.resolve().relative_to(_ENGINE_ROOT.parent)
    except ValueError:
        rel = path
    return _scan_source(str(rel), path.read_text(encoding="utf-8"))


def _iter_scanned_files() -> list[Path]:
    """Every ``*.py`` under the engine and skills roots, minus exclusions.

    Excludes (i) the allowlisted store-module files, (ii) anything under a
    ``tests/`` directory (test fixtures intentionally exercise raw access), and
    (iii) ``__pycache__``.
    """
    paths: list[Path] = []
    for root in (_ENGINE_ROOT, _SKILLS_ROOT):
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.py")):
            resolved = p.resolve()
            if resolved in _ALLOWLIST_RESOLVED:
                continue
            parts = resolved.parts
            if "tests" in parts or "__pycache__" in parts:
                continue
            paths.append(p)
    return paths


def _scan_tree_for_violations() -> list[str]:
    """Aggregate offenders across the whole scanned source set."""
    offenders: list[str] = []
    for p in _iter_scanned_files():
        offenders.extend(_scan_file(p))
    return offenders


def _assert_allowlist_exists(paths) -> None:
    """Fail visibly (AssertionError naming the path) if any allowlist entry is missing."""
    for path in paths:
        assert path.exists(), f"allowlisted store file missing: {path}"


def test_real_tree_has_no_out_of_module_store_access():
    offenders = _scan_tree_for_violations()
    assert offenders == [], (
        "direct inventory.db/inventory.jsonl access outside the store module at: "
        + "; ".join(offenders)
    )


def test_allowlist_is_explicit_and_exists():
    # Allowlist is a literal enumeration of existing store-module files.
    _assert_allowlist_exists(_ALLOWLIST)


# ---------------------------------------------------------------------------
# Non-vacuity controls. The deliberate-violation fixtures are in-test source
# *strings* fed to ``_scan_source`` — never real ``.py`` files in the scanned
# tree — so they prove the guard fires without polluting the real-tree scan
# (criterion 4: "deliberate-violation fixture ... excluded from the real tree").
# ---------------------------------------------------------------------------


def test_guard_is_not_vacuous_positive_control_db():
    # A synthetic out-of-module source that connects to the DB path must be flagged.
    offending = (
        "def load():\n"
        "    import sqlite3\n"
        '    return sqlite3.connect("inventory/inventory.db")\n'
    )
    offenders = _scan_source("fake/driver.py", offending)
    assert len(offenders) == 1
    assert _DB_NAME in offenders[0]
    assert offenders[0].startswith("fake/driver.py:3:")


def test_guard_is_not_vacuous_positive_control_jsonl():
    # A synthetic out-of-module source that reads/parses the raw JSONL must be flagged.
    offending = (
        "import json\n"
        "def load():\n"
        '    with open("inventory/inventory.jsonl") as fh:\n'
        "        return [json.loads(line) for line in fh]\n"
    )
    offenders = _scan_source("fake/driver.py", offending)
    assert len(offenders) >= 1
    assert _JSONL_NAME in offenders[0]
    assert offenders[0].startswith("fake/driver.py:3:")


def test_guard_allows_clean_source():
    # A clean source that routes through the store API has zero offenders.
    clean = (
        "from inventory.store import InventoryStore\n"
        "def load(root):\n"
        "    return InventoryStore(root).read()\n"
    )
    assert _scan_source("fake/driver.py", clean) == []


def test_guard_ignores_bare_filename_mention_without_access():
    # A docstring/comment that names the artifact but performs no access is NOT a
    # violation (mirrors ``record.py``'s legitimate docstring mention).
    benign = (
        '"""This module documents the inventory.jsonl record schema."""\n'
        "def describe():\n"
        "    return 'inventory.db is a derived read index'\n"
    )
    assert _scan_source("fake/record.py", benign) == []


def test_allowlist_missing_path_fails_visibly():
    # An allowlist entry pointing at a non-existent file fails visibly, naming
    # the missing path (Error Cases row 3 — guard configuration error).
    with pytest.raises(AssertionError) as exc:
        _assert_allowlist_exists((_INVENTORY_DIR / "does_not_exist.py",))
    assert "does_not_exist.py" in str(exc.value)
