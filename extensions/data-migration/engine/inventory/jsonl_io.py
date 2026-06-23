"""Atomic JSONL reader/writer for the inventory store.

* :func:`read_jsonl` parses ``inventory.jsonl`` into :class:`StoreRecord`s, tracking
  1-based line numbers so a bad line surfaces ``MALFORMED_JSONL`` naming the line
  (invalid JSON *or* a record missing a required key). ``metadata`` defaults to
  ``{}`` when absent.
* :func:`write_jsonl` serializes via the canonical serializer and commits with a
  temp-file + ``os.replace`` in the **same directory** (atomic on POSIX), so a crash
  mid-write leaves the prior committed file intact and never a torn file. On any
  failure the temp file is cleaned up — no ``*.tmp`` residue.

Both functions accept **pre-resolved** paths: path containment (``..``/absolute/
symlinked-leaf rejection) is the store's job (:mod:`inventory.store`, Task 6), not
the IO layer's.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List

from .errors import MALFORMED_JSONL, StoreError
from .record import StoreRecord, to_canonical_jsonl

_REQUIRED_KEYS = ("id", "entity_type")


def read_jsonl(path: os.PathLike | str) -> List[StoreRecord]:
    """Parse a JSONL file into :class:`StoreRecord`s.

    Raises ``StoreError(MALFORMED_JSONL, "line N")`` for the first line that is not
    valid JSON or is missing a required key (``id`` / ``entity_type``). An empty or
    blank line is skipped. A missing file yields an empty list (the store treats an
    absent JSONL as an empty truth).
    """
    p = Path(path)
    if not p.exists():
        return []

    records: List[StoreRecord] = []
    text = p.read_text(encoding="utf-8")
    for lineno, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
        except (ValueError, json.JSONDecodeError):
            raise StoreError(MALFORMED_JSONL, f"line {lineno}") from None
        if not isinstance(obj, dict) or any(k not in obj for k in _REQUIRED_KEYS):
            raise StoreError(MALFORMED_JSONL, f"line {lineno}")
        records.append(
            StoreRecord(
                id=obj["id"],
                entity_type=obj["entity_type"],
                upstreams=list(obj.get("upstreams") or []),
                metadata=dict(obj.get("metadata") or {}),
            )
        )
    return records


def write_jsonl(path: os.PathLike | str, records: List[StoreRecord]) -> None:
    """Write records as canonical JSONL via temp-file + atomic ``os.replace``.

    The temp file is created in the same directory as ``path`` (so ``os.replace`` is
    an atomic same-filesystem rename) and fsync'd before the rename. On any failure
    the temp file is removed and the prior committed file is left intact.
    """
    p = Path(path)
    payload = to_canonical_jsonl(records)
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, p)
    except BaseException:
        # Clean up the temp file on any failure (including a patched os.replace
        # raising in tests) so no *.tmp residue is left and the prior file survives.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
