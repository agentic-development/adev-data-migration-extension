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

from .errors import BackendError
from .roles import EdgeResult, RegisterResult
from .types import (
    DependencyEdge,
    EntityRecord,
    validate_entity_id,
)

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
        """Translate a non-zero bridge outcome into a named ``BackendError``."""

        code = None
        detail = ""
        if isinstance(parsed, dict):
            code = parsed.get("error")
            detail = str(parsed.get("detail", ""))[:128]
        # Task 5 maps STATUS_SINK_UNAVAILABLE / BACKEND_PROJECTION_ERROR fully;
        # for now surface whatever named code the bridge emitted.
        raise BackendError(code or "BACKEND_PROJECTION_ERROR", detail or op)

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
            records.append(
                EntityRecord(id=key, entity_type=entity_type, upstreams=upstreams)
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
                continue
            self._bridge("create", {"title": ent.id, "type": "feature"})
            existing[ent.id] = {"title": ent.id}
            result.created.append(ent.id)
        return result

    def create_edges(self, edges: Iterable[DependencyEdge]) -> EdgeResult:
        edges = list(edges)
        for edge in edges:
            validate_entity_id(edge.from_)
            validate_entity_id(edge.to)

        index = self._issue_index()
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
