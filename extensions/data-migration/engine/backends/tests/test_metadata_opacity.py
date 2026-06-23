"""Grep-guard: the engine never reads ``metadata`` keys (opacity invariant).

``EntityRecord.metadata`` is an opaque consumer bag. Only the adapters that
persist it (``fake``/``adev_native``/``beads``) and the inventory store may touch
its contents; no engine module may branch on a metadata KEY (``.metadata[...]``
or ``.metadata.get(...)``). This guard FAILS if a future change makes the engine
read the bag — pinning constitution Principle 3 ("the engine never reads the keys").
"""

from __future__ import annotations

import pathlib
import re

# This test lives at engine/backends/tests/; parents[2] is the engine root.
ENGINE = pathlib.Path(__file__).resolve().parents[2]

# Adapter files that legitimately persist the bag (pack/parse it into their
# substrate). The inventory store is excluded via the path check below.
ALLOW = {
    "backends/fake.py",
    "backends/adev_native.py",
    "backends/beads.py",
}

# A read of a metadata KEY: `.metadata[` (subscript) or `.metadata.get(` (lookup).
# Whole-bag reads (`.metadata ==`, passing the dict through) are opacity-preserving
# and intentionally NOT matched.
_KEY_READ = re.compile(r"\.metadata\s*(\[|\.get\()")


def test_no_engine_module_reads_metadata_keys():
    offenders = []
    for path in ENGINE.rglob("*.py"):
        rel = path.relative_to(ENGINE).as_posix()
        if "tests/" in rel or rel.startswith("inventory/") or rel in ALLOW:
            continue
        if _KEY_READ.search(path.read_text(encoding="utf-8")):
            offenders.append(rel)
    assert offenders == [], f"engine modules read metadata keys: {offenders}"
