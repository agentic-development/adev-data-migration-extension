"""Append-only per-entity lifecycle log: reader/writer substrate.

This module is the engine's phase-state substrate (constitution: "Disk + backend are
the only truth … single writer per derived state"). One JSONL file per entity slug at
``.context-index/migration-state/<slug>.jsonl``; each line is one ``phase_transition``
event. :func:`append_transition` is the **sole mutator** (atomic single-line
``O_APPEND``); :func:`iter_events` / :func:`last_transition` are read-only and
**filter by the exact ``entity`` id** so co-mingled events from other entities sharing
the same slug file are never misattributed (the spec's sole integrity boundary).

Tolerated faults are counted and surfaced (constitution "Fail visibly, never
silently"): a malformed *historical* line is recorded in a returned ``skipped[]`` list
(1-based line numbers) and the read still succeeds; a malformed line in the
resolved-last position escalates to :data:`LOG_LAST_LINE_CORRUPT` rather than silently
falling back to a stale earlier line.

All log paths pass the shared path-safety guard (:func:`path_safety.safe_resolve`)
before any read or append.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

from lifecycle_errors import (
    EVIDENCE_TOO_LARGE,
    INVALID_EVIDENCE,
    LOG_APPEND_ERROR,
    LOG_LAST_LINE_CORRUPT,
    LifecycleError,
    bound_echo,
)
from path_safety import safe_resolve

EVENT_TYPE = "phase_transition"

# The migration phase log's default home — the single canonical definition every
# engine CLI imports (no per-CLI duplication). It is deliberately the migration
# engine's OWN namespace, distinct from adev's ``.context-index/lifecycle-state/``:
# adev is the sole writer of ``lifecycle-state/`` (its spec lifecycle log), and a
# ``pipeline``-kind driver authors an adev spec named after the migration entity, so
# both would otherwise target the literally same ``<slug>.jsonl``. Co-mingling here
# is non-destructive (this log is append-only and reads filter by the exact entity
# id), but writing into adev's dir pollutes adev's log with foreign ``phase_transition``
# events its reader does not expect. Single-writer rule: the migration engine owns
# ``migration-state/``; adev owns ``lifecycle-state/``.
DEFAULT_LOG_DIR = ".context-index/migration-state"

# Evidence bound: serialized JSON must not exceed 4 KiB (spec EVIDENCE_TOO_LARGE).
MAX_EVIDENCE_BYTES = 4096


# ---------------------------------------------------------------------------
# Evidence bounding (Principle 4: evidence is never a credential sink).
# ---------------------------------------------------------------------------


def _has_non_printable(value: Any) -> bool:
    """True if any string anywhere in ``value`` carries a non-printable character."""
    if isinstance(value, str):
        return not value.isprintable()
    if isinstance(value, dict):
        return any(
            _has_non_printable(k) or _has_non_printable(v) for k, v in value.items()
        )
    if isinstance(value, (list, tuple)):
        return any(_has_non_printable(item) for item in value)
    return False


def validate_evidence(evidence: Any) -> None:
    """Reject oversized or non-printable evidence; return ``None`` when acceptable.

    Evidence is bounded (<= :data:`MAX_EVIDENCE_BYTES` serialized) and printable-only,
    never a credential sink. Raises :class:`LifecycleError` with
    :data:`EVIDENCE_TOO_LARGE` or :data:`INVALID_EVIDENCE` (exit code 2).
    """
    if evidence is None:
        return
    try:
        serialized = json.dumps(evidence, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise LifecycleError(INVALID_EVIDENCE, "evidence is not JSON-serializable") from exc
    if len(serialized.encode("utf-8")) > MAX_EVIDENCE_BYTES:
        raise LifecycleError(
            EVIDENCE_TOO_LARGE,
            f"{len(serialized.encode('utf-8'))} bytes > {MAX_EVIDENCE_BYTES}",
        )
    if _has_non_printable(evidence):
        raise LifecycleError(INVALID_EVIDENCE, "evidence contains non-printable characters")


# ---------------------------------------------------------------------------
# Reads (entity-filtered; tolerated faults counted).
# ---------------------------------------------------------------------------


def iter_events(
    project_root: os.PathLike | str,
    log_path: os.PathLike | str,
    entity: str,
) -> tuple[list[dict], list[int]]:
    """Return ``(events, skipped)`` for ``entity`` from the log at ``log_path``.

    The path is screened by :func:`path_safety.safe_resolve` (raises ``PathEscape``)
    before any read. A missing log reads as empty. Each physical line is parsed with
    :func:`json.loads`; a line that fails to parse OR is not a JSON object is recorded
    by 1-based line number in ``skipped`` (never silently dropped). Surviving events
    are filtered to those whose ``entity`` field exactly equals ``entity``.
    """
    resolved = safe_resolve(project_root, log_path)  # raises PathEscape before any read
    if not os.path.exists(resolved):
        return [], []

    events: list[dict] = []
    skipped: list[int] = []
    with open(resolved, "r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            stripped = raw.strip()
            if not stripped:
                continue  # blank lines are not events and are not corruption
            try:
                obj = json.loads(stripped)
            except (json.JSONDecodeError, ValueError):
                skipped.append(line_no)
                continue
            if not isinstance(obj, dict):
                skipped.append(line_no)
                continue
            if obj.get("entity") == entity:
                events.append(obj)
    return events, skipped


def _last_physical_line_is_malformed(
    project_root: os.PathLike | str, log_path: os.PathLike | str
) -> bool:
    """True when the final non-blank physical line of the log fails to parse.

    A trailing malformed record means the resolved-last state is untrustworthy: per the
    spec, ``last_transition`` must escalate rather than silently report a stale earlier
    phase.
    """
    resolved = safe_resolve(project_root, log_path)
    if not os.path.exists(resolved):
        return False
    last_nonblank = ""
    with open(resolved, "r", encoding="utf-8") as fh:
        for raw in fh:
            stripped = raw.strip()
            if stripped:
                last_nonblank = stripped
    if not last_nonblank:
        return False
    try:
        obj = json.loads(last_nonblank)
    except (json.JSONDecodeError, ValueError):
        return True
    return not isinstance(obj, dict)


def last_transition(
    project_root: os.PathLike | str,
    log_path: os.PathLike | str,
    entity: str,
) -> dict | None:
    """Resolve the latest ``phase_transition`` event for ``entity``, or ``None``.

    Returns the last entity-matching event in file order, or ``None`` when the entity
    has no events (including a missing log). If the final physical line of the log is
    itself malformed, raises :class:`LifecycleError` with :data:`LOG_LAST_LINE_CORRUPT`
    (exit code 2) — never a silent fall-back to a stale earlier line.
    """
    if _last_physical_line_is_malformed(project_root, log_path):
        raise LifecycleError(
            LOG_LAST_LINE_CORRUPT,
            bound_echo(os.fspath(log_path)),
        )
    events, _ = iter_events(project_root, log_path, entity)
    if not events:
        return None
    return events[-1]


# ---------------------------------------------------------------------------
# Write (the single mutator; atomic single-line append).
# ---------------------------------------------------------------------------


def append_transition(
    project_root: os.PathLike | str,
    log_path: os.PathLike | str,
    *,
    entity: str,
    from_: str,
    to: str,
    evidence: Any = None,
    blocker_reason: str | None = None,
) -> dict:
    """Atomically append one validated ``phase_transition`` event; return the event.

    The path is screened by :func:`path_safety.safe_resolve` before any write. Evidence
    is validated (:func:`validate_evidence`) **before** the write so a rejected evidence
    blob leaves the log byte-unchanged. The event carries an ISO-8601 UTC ``ts`` and is
    written as a single ``O_APPEND`` line so a crash never leaves a torn record. On any
    OS-level write failure, raises :class:`LifecycleError` with :data:`LOG_APPEND_ERROR`
    (exit code 2), leaving the file unchanged.
    """
    resolved = safe_resolve(project_root, log_path)  # raises PathEscape before any write
    validate_evidence(evidence)  # raises before any write

    event: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "entity": entity,
        "event_type": EVENT_TYPE,
        "from": from_,
        "to": to,
    }
    if evidence is not None:
        event["evidence"] = evidence
    if blocker_reason is not None:
        event["blocker_reason"] = blocker_reason

    line = json.dumps(event, ensure_ascii=False) + "\n"
    data = line.encode("utf-8")

    try:
        fd = os.open(resolved, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            written = os.write(fd, data)
            if written != len(data):
                raise OSError(f"short write: {written} of {len(data)} bytes")
        finally:
            os.close(fd)
    except OSError as exc:
        raise LifecycleError(LOG_APPEND_ERROR, bound_echo(str(exc))) from exc

    return event
