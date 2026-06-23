"""Store-local entity record + canonical (byte-stable) JSON serialization.

The store persists ``{id, entity_type, upstreams[], metadata{}}`` as one canonical
JSON object per line in ``inventory.jsonl``. This module owns:

* :class:`StoreRecord` — the store-local record (a deliberate sibling of, *not* a
  mutation of, ``backends.EntityRecord``; adding the opaque ``metadata`` bag to the
  canonical record is an approval-gated cross-module change deferred per the spec);
* :func:`validate_id` — the **sole** ``<entity_type>:<slug>`` id-grammar guard (the
  graph layer does not re-validate), reusing the exact pattern from
  ``backends.types`` plus control-char and length bounds;
* :func:`to_canonical_json` / :func:`to_canonical_jsonl` — deterministic, byte-stable
  serialization (sorted keys, id-sorted records, compact separators, trailing newline).

``metadata`` is opaque: the store round-trips it verbatim and never inspects values
(Principle 4 — it must hold credential *names*, never literal secrets). The only
metadata guard is JSON-serializability (:data:`INVALID_METADATA`), enforced here
because the store is the single-writer chokepoint.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List

# Reuse the exact id grammar from the backend abstraction — do NOT re-derive it.
from backends.types import _ENTITY_ID_RE

from .errors import INVALID_ENTITY_ID, INVALID_METADATA, StoreError

# Length bound on an entity id (matches the engine-wide 128-char echo bound; an id
# longer than this is rejected outright rather than silently truncated).
_ID_MAX_LEN = 128


def validate_id(entity_id: str) -> str:
    """Return ``entity_id`` unchanged if it is a legal ``<entity_type>:<slug>`` id.

    Rejects (with ``StoreError(INVALID_ENTITY_ID, ...)``, exit 2):

    * a non-string or a value that does not match the grammar;
    * a value containing control characters / newlines (non-printables);
    * a value exceeding :data:`_ID_MAX_LEN`.

    The store is the sole id-grammar validator (spec Behaviors).
    """
    if not isinstance(entity_id, str):
        raise StoreError(INVALID_ENTITY_ID, "")
    if len(entity_id) > _ID_MAX_LEN:
        raise StoreError(INVALID_ENTITY_ID, entity_id)
    # Reject any non-printable (control char / newline / NUL) before the grammar
    # match — the grammar's character classes already exclude them, but an explicit
    # check makes the failure mode unambiguous.
    if any(not ch.isprintable() for ch in entity_id):
        raise StoreError(INVALID_ENTITY_ID, entity_id)
    if not _ENTITY_ID_RE.match(entity_id):
        raise StoreError(INVALID_ENTITY_ID, entity_id)
    return entity_id


@dataclass
class StoreRecord:
    """A migration entity as the inventory store persists it.

    ``id`` is the ``<entity_type>:<slug>`` cross-adapter key. ``upstreams`` lists
    upstream entity ids. ``metadata`` is an opaque dict the store round-trips
    verbatim (defaulting to ``{}`` when absent) and never interprets.
    """

    id: str
    entity_type: str
    upstreams: List[str] = field(default_factory=list)
    metadata: Dict[str, object] = field(default_factory=dict)


def _validate_metadata(metadata: Dict[str, object]) -> None:
    """Raise ``INVALID_METADATA`` (naming the key) if any value is not serializable.

    The store never inspects metadata *semantics* — only that the bag round-trips
    through JSON. A non-serializable value names the offending key so the failure is
    visible (Principle 6).
    """
    for key, value in metadata.items():
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            raise StoreError(INVALID_METADATA, str(key)) from None


def to_canonical_json(record: StoreRecord) -> str:
    """Serialize one record to a canonical, single-line JSON string.

    Validates the id grammar and metadata serializability first, then emits with
    sorted keys and compact separators. No trailing newline (the JSONL layer adds
    one per line).
    """
    validate_id(record.id)
    _validate_metadata(record.metadata)
    payload = {
        "id": record.id,
        "entity_type": record.entity_type,
        "upstreams": list(record.upstreams),
        "metadata": record.metadata,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def to_canonical_jsonl(records: List[StoreRecord]) -> str:
    """Serialize records to canonical JSONL: id-sorted, one object per line, trailing newline.

    Output is byte-stable: re-serializing the same record set (in any input order)
    produces identical bytes.
    """
    ordered = sorted(records, key=lambda r: r.id)
    if not ordered:
        return ""
    return "".join(to_canonical_json(rec) + "\n" for rec in ordered)
