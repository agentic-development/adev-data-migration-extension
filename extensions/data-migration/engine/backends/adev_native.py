"""adev-native backend adapter — the three roles over adev's task board.

``AdevNativeBackend`` implements ``EntitySource`` + ``StatusSink`` +
``EntityRegistrar`` over adev's own issue board (``tasks.json`` via
``getIssueManager``), so a consumer on the adev-native backend gets the full
migration board with zero extra infrastructure.

Mapping (normative, from the spec):

============================ ====================================================
Backend concept              adev-native representation
============================ ====================================================
``EntityRecord``             one issue whose ``title`` is the ``<entity_type>:<slug>`` key
``phase_status`` + ``state`` ``phase:<P>`` / ``phase-state:<S>`` tokens in ``notes``
``blocked_reason``           a ``blocked-reason:<code>`` token in ``notes``
``DependencyEdge{from,to}``  an issue dependency link (``addDependency`` downstream->upstream)
============================ ====================================================

The adev board's ``validateIssue`` persists only a fixed field allowlist
(``title``/``notes``/``dependencies``/... ); custom keys are dropped. The adapter
therefore carries the entity key in ``title`` and packs the projection tokens
into ``notes`` (a surviving free-text field), reconstructing them on read.

The Python adapter never imports the Node board directly: it shells the thin
``adev_board_bridge.mjs`` seam with ``subprocess.run(argv, shell=False)`` (no
string-join), one JSON line per op. The adev lib is located by the ``ADEV_ROOT``
env-var NAME (credentials/paths by name only).
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .errors import (
    BACKEND_PROJECTION_ERROR,
    INVALID_STATE,
    STATUS_SINK_UNAVAILABLE,
    BackendError,
)
from .roles import EdgeResult, RegisterResult
from .types import (
    BlockedReason,
    DependencyEdge,
    EntityRecord,
    PhaseState,
    validate_entity_id,
)

_VALID_STATES = {s.value for s in PhaseState}
_VALID_REASONS = {r.value for r in BlockedReason}

# Projection tokens packed into the issue's notes field (a surviving free-text
# field — the board drops unknown keys). Format: "phase:<P> phase-state:<S>
# blocked-reason:<C>"; absent tokens mean the projection field is unset.
_PHASE_TOKEN = "phase:"
_STATE_TOKEN = "phase-state:"
_REASON_TOKEN = "blocked-reason:"

# The bridge lives beside this module.
_BRIDGE = Path(__file__).resolve().parent / "adev_board_bridge.mjs"


class AdevNativeBackend:
    """A ``BackendAdapter`` over the adev issue board, driven via the Node bridge.

    ``project_root`` is the consumer project root whose
    ``.context-index/manifest.yaml`` selects the task backend (``json``/``file``).
    ``node_bin`` and ``adev_root`` are resolvable by name for testability; both
    default to the ambient environment.
    """

    def __init__(
        self,
        project_root: str,
        *,
        node_bin: str = "node",
        adev_root: Optional[str] = None,
    ) -> None:
        self.project_root = str(project_root)
        self._node_bin = node_bin
        # Resolved by NAME (env var), never an inlined path — credentials/paths
        # by name only. Falls back to the ambient ADEV_ROOT at call time.
        self._adev_root = adev_root

    # -- bridge seam -------------------------------------------------------

    def _bridge(self, op: str, args: Optional[dict] = None) -> object:
        """Run one bridge op and return its parsed JSON result.

        Maps the bridge's named-error outcomes onto ``BackendError`` (Task 5
        hardens the full mapping). Never surfaces a raw stack trace or token.
        """

        env = dict(os.environ)
        if self._adev_root:
            env["ADEV_ROOT"] = self._adev_root

        payload = json.dumps({"project_root": self.project_root, "args": args or {}})
        proc = subprocess.run(
            [self._node_bin, str(_BRIDGE), op],
            input=payload,
            capture_output=True,
            text=True,
            env=env,
            shell=False,
        )
        out = (proc.stdout or "").strip()
        parsed: object = None
        if out:
            try:
                parsed = json.loads(out)
            except json.JSONDecodeError:
                parsed = None

        if proc.returncode != 0:
            self._raise_bridge_error(parsed, op)
        return parsed

    def _raise_bridge_error(self, parsed: object, op: str) -> None:
        """Translate a non-zero bridge outcome into a named ``BackendError``.

        The bridge reports either ``STATUS_SINK_UNAVAILABLE`` (the board could
        not be instantiated) or ``BACKEND_PROJECTION_ERROR`` (a runtime board
        call failed). For the latter, the ``<entity-or-edge>`` detail suffix is
        bounded to 128 chars and sanitized to a single line so no raw stack
        trace, exception object, or token/cookie/bearer value leaks (Principle 4/6).
        """

        code = parsed.get("error") if isinstance(parsed, dict) else None
        if code == STATUS_SINK_UNAVAILABLE:
            raise BackendError(STATUS_SINK_UNAVAILABLE, "")

        detail = ""
        if isinstance(parsed, dict):
            detail = str(parsed.get("detail", ""))
        # Collapse whitespace (drops any embedded newlines/stack) then bound.
        detail = " ".join(detail.split())[:128] or op
        raise BackendError(BACKEND_PROJECTION_ERROR, detail)

    # -- board <-> entity helpers -----------------------------------------

    def _list_issues(self) -> List[dict]:
        result = self._bridge("list", {})
        return list(result) if isinstance(result, list) else []

    def _issue_index(self) -> Dict[str, dict]:
        """Map entity-id (issue title) -> issue dict, migration-keyed issues only."""

        index: Dict[str, dict] = {}
        for issue in self._list_issues():
            title = issue.get("title")
            if isinstance(title, str) and ":" in title:
                index[title] = issue
        return index

    @staticmethod
    def _parse_notes(notes: object) -> Dict[str, Optional[str]]:
        """Parse the phase/state/blocked-reason projection tokens from notes."""

        text = notes if isinstance(notes, str) else ""
        fields: Dict[str, Optional[str]] = {
            "phase_status": None,
            "state": None,
            "blocked_reason": None,
        }
        for tok in text.split():
            if tok.startswith(_PHASE_TOKEN):
                fields["phase_status"] = tok[len(_PHASE_TOKEN):] or None
            elif tok.startswith(_STATE_TOKEN):
                fields["state"] = tok[len(_STATE_TOKEN):] or None
            elif tok.startswith(_REASON_TOKEN):
                fields["blocked_reason"] = tok[len(_REASON_TOKEN):] or None
        return fields

    @staticmethod
    def _render_notes(
        phase: Optional[str], state: Optional[str], reason: Optional[str]
    ) -> str:
        """Render the projection tokens back into a notes string."""

        parts: List[str] = []
        if phase is not None:
            parts.append(f"{_PHASE_TOKEN}{phase}")
        if state is not None:
            parts.append(f"{_STATE_TOKEN}{state}")
        if reason is not None:
            parts.append(f"{_REASON_TOKEN}{reason}")
        return " ".join(parts)

    def _require_issue(self, entity_id: str, index: Dict[str, dict]) -> dict:
        """Return the keyed issue for ``entity_id`` or raise ``INVALID_STATE``."""

        issue = index.get(entity_id)
        if issue is None:
            raise BackendError(INVALID_STATE, f"unknown entity {entity_id}")
        return issue

    def _ensure_issue(self, entity_id: str, index: Dict[str, dict]) -> dict:
        """Return the keyed issue for ``entity_id``, creating it if absent.

        Mirrors the fake's edge semantics, where ``create_edges``/``sync_edges``
        do not require the endpoints to have been pre-registered.
        """

        issue = index.get(entity_id)
        if issue is None:
            issue = self._bridge("create", {"title": entity_id, "type": "feature"})
            if not isinstance(issue, dict):
                issue = {"title": entity_id}
            index[entity_id] = issue
        return issue

    # -- EntitySource ------------------------------------------------------

    def list_entities(self) -> List[EntityRecord]:
        """Reconstruct one ``EntityRecord`` per migration issue from the board.

        Read-only. ``entity_type`` is parsed from the ``<entity_type>:<slug>``
        title key; ``upstreams`` are rebuilt by mapping each board dependency id
        back to the keyed title of the upstream issue. Non-migration issues
        (titles without a ``<type>:<slug>`` key) are excluded.
        """

        issues = self._list_issues()
        # board-id -> entity-id (title), for migration-keyed issues only.
        id_to_key: Dict[str, str] = {}
        keyed: List[dict] = []
        for issue in issues:
            title = issue.get("title")
            if isinstance(title, str) and ":" in title:
                keyed.append(issue)
                bid = issue.get("id")
                if bid is not None:
                    id_to_key[bid] = title

        records: List[EntityRecord] = []
        for issue in keyed:
            key = issue["title"]
            entity_type = key.split(":", 1)[0]
            upstreams = [
                id_to_key[dep]
                for dep in (issue.get("dependencies") or [])
                if dep in id_to_key
            ]
            proj = self._parse_notes(issue.get("notes"))
            records.append(
                EntityRecord(
                    id=key,
                    entity_type=entity_type,
                    upstreams=upstreams,
                    phase_status=proj["phase_status"],
                    state=proj["state"],
                    blocked_reason=proj["blocked_reason"],
                )
            )
        return records

    # -- EntityRegistrar ---------------------------------------------------

    def register_entities(self, entities: Iterable[EntityRecord]) -> RegisterResult:
        entities = list(entities)
        # Validate every id up front so a malformed id fails before any write.
        for ent in entities:
            validate_entity_id(ent.id)
            for up in ent.upstreams:
                validate_entity_id(up)

        existing = self._issue_index()
        result = RegisterResult()
        for ent in entities:
            if ent.id in existing:
                # Keyed issue already present — dedupe by id, no duplicate.
                result.unchanged.append(ent.id)
            else:
                issue = self._bridge("create", {"title": ent.id, "type": "feature"})
                existing[ent.id] = issue if isinstance(issue, dict) else {"title": ent.id}
                result.created.append(ent.id)

        # Persist each entity's declared upstreams as dependency links so a
        # subsequent list_entities round-trips them (idempotent — links dedupe).
        upstream_edges = [
            DependencyEdge(from_=ent.id, to=up)
            for ent in entities
            for up in ent.upstreams
        ]
        if upstream_edges:
            self._create_edges_with_index(upstream_edges, existing)
        return result

    def create_edges(self, edges: Iterable[DependencyEdge]) -> EdgeResult:
        edges = list(edges)
        for edge in edges:
            validate_entity_id(edge.from_)
            validate_entity_id(edge.to)
        return self._create_edges_with_index(edges, self._issue_index())

    def _create_edges_with_index(
        self, edges: List[DependencyEdge], index: Dict[str, dict]
    ) -> EdgeResult:
        """Create the given edges as dependency links against a known issue index.

        Auto-creates absent endpoints (mirrors the fake). Dedupes by the board
        link so re-creating an existing edge is reported as ``unchanged``.
        """

        result = EdgeResult()
        for edge in edges:
            down = self._ensure_issue(edge.from_, index)
            up = self._ensure_issue(edge.to, index)
            existing_deps = down.get("dependencies") or []
            if up.get("id") in existing_deps:
                result.unchanged.append(edge)
                continue
            self._bridge(
                "add-dependency",
                {"issue_id": down.get("id"), "depends_on_id": up.get("id")},
            )
            # Reflect the new link locally so a repeated edge in this batch dedupes.
            down.setdefault("dependencies", [])
            if up.get("id") not in down["dependencies"]:
                down["dependencies"].append(up.get("id"))
            result.created.append(edge)
        return result

    # -- StatusSink --------------------------------------------------------

    def upsert_status(self, entity_id: str, phase: str, state: str) -> None:
        """Set the issue's phase/phase-state tokens; idempotent on unchanged values.

        Rejects a state outside ``PhaseState`` with ``INVALID_STATE``. When the
        state leaves ``blocked``, any stale ``blocked-reason`` is cleared.
        """

        validate_entity_id(entity_id)
        if state not in _VALID_STATES:
            raise BackendError(INVALID_STATE, state)

        index = self._issue_index()
        issue = self._require_issue(entity_id, index)
        current = self._parse_notes(issue.get("notes"))
        # Clear a stale blocked_reason when leaving the blocked state.
        new_reason = (
            current["blocked_reason"] if state == PhaseState.BLOCKED.value else None
        )
        if (
            current["phase_status"] == phase
            and current["state"] == state
            and current["blocked_reason"] == new_reason
        ):
            return  # idempotent no-op — no board write, no churn.
        notes = self._render_notes(phase, state, new_reason)
        self._bridge("update", {"id": issue.get("id"), "changes": {"notes": notes}})

    def set_blocked_reason(self, entity_id: str, reason: str) -> None:
        """Set the ``blocked-reason`` token; non-enumerated reason -> ``INVALID_STATE``.

        There is no separate ``INVALID_REASON`` code — a reason outside
        ``BlockedReason`` surfaces the single canonical ``INVALID_STATE``.
        """

        validate_entity_id(entity_id)
        if reason not in _VALID_REASONS:
            raise BackendError(INVALID_STATE, reason)

        index = self._issue_index()
        issue = self._require_issue(entity_id, index)
        current = self._parse_notes(issue.get("notes"))
        if current["blocked_reason"] == reason:
            return  # idempotent no-op.
        notes = self._render_notes(current["phase_status"], current["state"], reason)
        self._bridge("update", {"id": issue.get("id"), "changes": {"notes": notes}})

    def sync_edges(self, edges: Iterable[DependencyEdge]) -> None:
        """Converge each downstream issue's dependency links to exactly ``edges``.

        Adds missing links and removes stale ones (not additive-only); no
        duplicate links. Endpoints are auto-created if absent (mirrors the fake).
        """

        target = list(edges)
        for edge in target:
            validate_entity_id(edge.from_)
            validate_entity_id(edge.to)

        index = self._issue_index()
        # Group the target upstream-set per downstream entity.
        wanted: Dict[str, set] = {}
        for edge in target:
            self._ensure_issue(edge.from_, index)
            self._ensure_issue(edge.to, index)
            wanted.setdefault(edge.from_, set()).add(edge.to)

        # For every migration-keyed downstream issue, converge its dependency
        # list to the wanted upstream board-ids (empty set removes all links).
        key_to_bid = {
            key: issue.get("id") for key, issue in index.items()
        }
        for key, issue in index.items():
            want_keys = wanted.get(key, set())
            want_bids = {key_to_bid[k] for k in want_keys if k in key_to_bid}
            have_bids = set(issue.get("dependencies") or [])
            if want_bids == have_bids:
                continue  # already converged — no churn.
            self._bridge(
                "update",
                {"id": issue.get("id"), "changes": {"dependencies": sorted(want_bids)}},
            )
            issue["dependencies"] = sorted(want_bids)
