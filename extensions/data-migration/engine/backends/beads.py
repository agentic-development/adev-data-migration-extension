"""beads backend adapter — the three roles over the beads (``br``) CLI.

``BeadsBackend`` implements ``EntitySource`` + ``StatusSink`` + ``EntityRegistrar``
over beads, for consumers whose task backend is beads. It mirrors the sibling
``AdevNativeBackend`` shape: a thin, injectable invoker seam shells ``br`` with
``subprocess.run(argv, shell=False)`` (no string-join), and the adapter maps the
backend-agnostic shapes onto the beads representation.

Mapping (normative, from the spec):

============================ ====================================================
Backend concept              beads representation
============================ ====================================================
``EntityRecord``             one epic whose title is the ``<entity_type>:<slug>`` key,
                             carrying an ``entity-type:<entity_type>`` label
``phase_status`` + ``state`` ``phase:<P>`` / ``phase-state:<S>`` labels
``blocked_reason``           a ``blocked-reason:<code>`` label
``DependencyEdge{from,to}``  a ``br dep add <from> <to>`` relation (downstream depends on upstream)
============================ ====================================================

``br`` is an OPTIONAL dependency: it is required only when this adapter is
selected. A missing ``br`` at runtime surfaces ``STATUS_SINK_UNAVAILABLE`` (exit 2),
never a silent skip. Tests inject an in-memory fake invoker (``FakeBr``) so the
suite needs no real ``br`` in CI.

Flag-injection safety: every entity id and label value is VALIDATED against the
``<entity_type>:<slug>`` grammar / the enumerated label sets BEFORE it enters the
``br`` argv array, so no unvalidated string reaches the invoker — an id that
begins with ``--`` is rejected up front even though the invoker runs ``shell=False``.

Credentials/paths by name only: any beads remote/auth is referenced by env-var
NAME (see ``factory._make_beads``), never an inlined token.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
from typing import Any, Callable, Dict, Iterable, List, Optional, Protocol, Set, Tuple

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
    validate_metadata,
)

_VALID_STATES = {s.value for s in PhaseState}
_VALID_REASONS = {r.value for r in BlockedReason}

# `state` and `reason` are closed enums (validated above), but a `phase` name is
# contract-defined and open, yet it still becomes the value of a `phase:<phase>`
# label that is reconciled into the `br` argv. The spec requires every label
# value validated BEFORE argv so no unvalidated string reaches the invoker —
# blocking flag-injection like a value beginning with `-`, even under
# shell=False. Validate `phase` as a safe label token: a leading alphanumeric
# then word-ish chars, bounded length. Contract phases (e.g. ENUMERATE, LOAD,
# generate_target) pass; spaces, separators, and leading `-` do not.
_PHASE_LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")
_PHASE_ECHO_LIMIT = 128


def _validate_phase_label(phase: str) -> None:
    """Reject a ``phase`` that is not a safe ``br`` label token.

    Raises ``BackendError(INVALID_STATE, ...)`` (exit 2) — the adapter's
    fail-fast code for a label value outside its allowed form — echoing the
    offending value bounded to 128 chars so the failure is visible but bounded.
    """

    if (
        not isinstance(phase, str)
        or len(phase) > _PHASE_ECHO_LIMIT
        or not _PHASE_LABEL_RE.match(phase)
    ):
        echo = "" if not isinstance(phase, str) else phase[:_PHASE_ECHO_LIMIT]
        raise BackendError(INVALID_STATE, echo)

# Label prefixes. Format mirrors the adev-native projection tokens, but here each
# is a distinct beads label rather than a token packed into a notes field.
_ENTITY_TYPE_LABEL = "entity-type:"
_PHASE_LABEL = "phase:"
_STATE_LABEL = "phase-state:"
_REASON_LABEL = "blocked-reason:"
# The opaque metadata bag encodes as a single base64url label value so it carries
# no comma (the --labels CSV delimiter), no space, and no leading '-' — it passes
# the same pre-argv safety the other label values do, and survives CSV splitting.
_METADATA_LABEL = "metadata:"


def _encode_metadata(metadata: Dict[str, object]) -> str:
    """base64url-encode the compact, key-sorted JSON of ``metadata`` (no padding)."""

    raw = json.dumps(metadata, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_metadata(token: str) -> Dict[str, object]:
    """Inverse of :func:`_encode_metadata`; ``{}`` on any malformed token."""

    if not token:
        return {}
    pad = "=" * (-len(token) % 4)
    try:
        raw = base64.urlsafe_b64decode(token + pad)
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


class BrResult(Protocol):
    """The shape an invoker result must expose (``subprocess.CompletedProcess``)."""

    returncode: int
    stdout: str
    stderr: str


# An invoker is any callable mapping a ``br`` argv (WITHOUT the leading ``br``)
# to a result. The default shells the real ``br``; tests inject ``FakeBr``.
BrInvoker = Callable[[List[str]], BrResult]


def _bound_detail(text: str) -> str:
    """Collapse whitespace and bound to 128 chars (no raw stack/token leak)."""

    return " ".join((text or "").split())[:128]


def default_br_invoker(argv: List[str]) -> BrResult:
    """Default invoker: shell the real ``br`` with ``shell=False`` argv.

    Maps a missing ``br`` (``FileNotFoundError``) to ``STATUS_SINK_UNAVAILABLE``
    and a non-zero exit to ``BACKEND_PROJECTION_ERROR`` with a single-line detail
    bounded to 128 chars (the ``br`` stderr is sanitized — never a raw token).
    """

    try:
        proc = subprocess.run(
            ["br", *argv],
            capture_output=True,
            text=True,
            shell=False,
        )
    except FileNotFoundError:
        # br not on PATH while the adapter is selected — fail fast, never skip.
        raise BackendError(STATUS_SINK_UNAVAILABLE, "")

    if proc.returncode != 0:
        # Surface the br exit only via a bounded, sanitized detail — never raw
        # stdout/stderr that may carry a token or a full stack.
        detail = _bound_detail(proc.stderr or proc.stdout) or (argv[0] if argv else "br")
        raise BackendError(BACKEND_PROJECTION_ERROR, detail)
    return proc


class BeadsBackend:
    """A ``BackendAdapter`` over the beads ``br`` CLI, driven via an injected invoker.

    ``invoker`` defaults to the real ``br``-backed invoker but accepts an injected
    fake for tests (no real ``br`` needed). All ``br`` calls go through
    ``self._call``, which records nothing of its own — the invoker is the single
    seam, so the named-error mapping lives in the default invoker.
    """

    def __init__(self, *, invoker: Optional[BrInvoker] = None) -> None:
        self._invoker: BrInvoker = invoker if invoker is not None else default_br_invoker

    # -- invoker seam ------------------------------------------------------

    def _call(self, argv: List[str]) -> BrResult:
        """Run one ``br`` op through the invoker.

        The default invoker already maps failures to named ``BackendError``s. A
        fake invoker returns a non-zero result instead of raising; translate that
        here so both paths surface the same ``BACKEND_PROJECTION_ERROR``.
        """

        result = self._invoker(argv)
        if getattr(result, "returncode", 0) != 0:
            detail = _bound_detail(
                getattr(result, "stderr", "") or getattr(result, "stdout", "")
            ) or (argv[0] if argv else "br")
            raise BackendError(BACKEND_PROJECTION_ERROR, detail)
        return result

    # -- board read helpers ------------------------------------------------

    def _list_epics(self) -> List[Dict[str, Any]]:
        """Every epic issue, via ``br list --type epic --json`` (an ``issues`` array)."""

        out = self._call(["list", "--type", "epic", "--json"]).stdout or "{}"
        return list(json.loads(out).get("issues", []))

    def _epic_index(self) -> Dict[str, str]:
        """Map entity-id (epic title) -> board-id, migration-keyed epics only."""

        return {
            iss["title"]: iss["id"]
            for iss in self._list_epics()
            if ":" in (iss.get("title") or "")  # migration-keyed only
        }

    def _labels_of(self, board_id: str) -> Set[str]:
        """An epic's labels, via ``br list --id <board_id> --json``."""

        out = self._call(["list", "--id", board_id, "--json"]).stdout or "{}"
        issues = json.loads(out).get("issues", [])
        return set(issues[0].get("labels", [])) if issues else set()

    def _dep_pairs(self, board_ids: Iterable[str]) -> Set[Tuple[str, str]]:
        """Return the ``(downstream_id, upstream_id)`` board-id dependency pairs.

        ``br dep list <id>`` is per-issue, so query each epic; a row's
        ``depends_on_id`` is the upstream the issue (downstream) is blocked by.
        """

        pairs: Set[Tuple[str, str]] = set()
        for bid in board_ids:
            out = self._call(["dep", "list", bid, "--json"]).stdout or "[]"
            for dep in json.loads(out) or []:
                pairs.add((dep["issue_id"], dep["depends_on_id"]))
        return pairs

    def _ensure_epic(self, entity_id: str, index: Dict[str, str]) -> str:
        """Return the board-id for ``entity_id``, creating the epic if absent.

        Endpoints are auto-created so ``create_edges``/``sync_edges`` do not
        require the entities to have been pre-registered (mirrors the sibling).
        """

        board_id = index.get(entity_id)
        if board_id is None:
            board_id = self._create_epic(entity_id)
            index[entity_id] = board_id
        return board_id

    def _create_epic(
        self,
        entity_id: str,
        entity_type: Optional[str] = None,
        metadata: Optional[Dict[str, object]] = None,
    ) -> str:
        """Create one epic titled ``entity_id`` via ``br create --type epic --silent``.

        Attaches the ``entity-type:`` label (when given) and, for a non-empty
        ``metadata`` bag, a single ``metadata:<base64url(compact-json)>`` label —
        both joined into the one ``--labels`` CSV (base64url carries no comma, so
        CSV splitting stays correct). Returns the new epic's board id.
        """

        argv = ["create", entity_id, "--type", "epic"]
        labels: List[str] = []
        if entity_type is not None:
            labels.append(f"{_ENTITY_TYPE_LABEL}{entity_type}")
        if metadata:
            labels.append(f"{_METADATA_LABEL}{_encode_metadata(metadata)}")
        if labels:
            argv += ["--labels", ",".join(labels)]
        argv.append("--silent")
        return (self._call(argv).stdout or "").strip()

    # -- EntitySource ------------------------------------------------------

    def list_entities(self) -> List[EntityRecord]:
        """Reconstruct one ``EntityRecord`` per migration epic.

        Read-only. ``entity_type`` is parsed from the ``<entity_type>:<slug>``
        title key; ``upstreams`` are rebuilt from the ``br dep`` graph; the
        projection fields are parsed from the ``phase:``/``phase-state:``/
        ``blocked-reason:`` labels. Non-migration epics are excluded.
        """

        index = self._epic_index()  # title -> board_id (keyed epics only)
        id_to_key = {bid: key for key, bid in index.items()}
        deps = self._dep_pairs(index.values())

        records: List[EntityRecord] = []
        for key, board_id in index.items():
            entity_type = key.split(":", 1)[0]
            upstreams = sorted(
                id_to_key[to]
                for (frm, to) in deps
                if frm == board_id and to in id_to_key
            )
            labels = self._labels_of(board_id)
            md_token = _label_value(labels, _METADATA_LABEL)
            records.append(
                EntityRecord(
                    id=key,
                    entity_type=entity_type,
                    upstreams=upstreams,
                    phase_status=_label_value(labels, _PHASE_LABEL),
                    state=_label_value(labels, _STATE_LABEL),
                    blocked_reason=_label_value(labels, _REASON_LABEL),
                    metadata=_decode_metadata(md_token) if md_token else {},
                )
            )
        return records

    # -- EntityRegistrar ---------------------------------------------------

    def register_entities(self, entities: Iterable[EntityRecord]) -> RegisterResult:
        entities = list(entities)
        # Validate every id + metadata up front so a malformed id or a
        # non-serializable bag fails before any br write (no label reaches argv).
        for ent in entities:
            validate_entity_id(ent.id)
            validate_metadata(ent.metadata)
            for up in ent.upstreams:
                validate_entity_id(up)

        index = self._epic_index()
        result = RegisterResult()
        for ent in entities:
            if ent.id in index:
                result.unchanged.append(ent.id)
            else:
                # entity-type label is part of the dedupe key (title+label).
                index[ent.id] = self._create_epic(
                    ent.id, ent.entity_type, ent.metadata
                )
                result.created.append(ent.id)

        # Persist declared upstreams as br dep edges so a later list round-trips.
        upstream_edges = [
            DependencyEdge(from_=ent.id, to=up)
            for ent in entities
            for up in ent.upstreams
        ]
        if upstream_edges:
            self._create_edges_with_index(upstream_edges, index)
        return result

    def create_edges(self, edges: Iterable[DependencyEdge]) -> EdgeResult:
        edges = list(edges)
        for edge in edges:
            validate_entity_id(edge.from_)
            validate_entity_id(edge.to)
        return self._create_edges_with_index(edges, self._epic_index())

    def _create_edges_with_index(
        self, edges: List[DependencyEdge], index: Dict[str, str]
    ) -> EdgeResult:
        """Create the given ``br dep`` edges against a known epic index.

        Auto-creates absent endpoints. Dedupes against the current ``br dep``
        graph (and within the batch) so re-creating an edge reports ``unchanged``.
        """

        have = self._dep_pairs(index.values())
        result = EdgeResult()
        for edge in edges:
            down = self._ensure_epic(edge.from_, index)
            up = self._ensure_epic(edge.to, index)
            pair = (down, up)
            if pair in have:
                result.unchanged.append(edge)
                continue
            self._call(["dep", "add", down, up])
            have.add(pair)  # reflect locally so an in-batch repeat dedupes
            result.created.append(edge)
        return result

    # -- StatusSink --------------------------------------------------------

    def upsert_status(self, entity_id: str, phase: str, state: str) -> None:
        """Set the ``phase:``/``phase-state:`` labels; idempotent on unchanged values.

        Replaces (does not accumulate) the prior phase/phase-state labels. When
        the state leaves ``blocked``, any stale ``blocked-reason:`` is cleared.
        A state outside ``PhaseState`` raises ``INVALID_STATE`` (exit 2).
        """

        validate_entity_id(entity_id)
        if state not in _VALID_STATES:
            raise BackendError(INVALID_STATE, state)
        _validate_phase_label(phase)

        board_id = self._require_epic(entity_id)
        labels = self._labels_of(board_id)

        want: Set[str] = set(labels)
        want = {
            lab for lab in want
            if not lab.startswith(_PHASE_LABEL) and not lab.startswith(_STATE_LABEL)
        }
        want.add(f"{_PHASE_LABEL}{phase}")
        want.add(f"{_STATE_LABEL}{state}")
        # Clear a stale blocked-reason when leaving the blocked state.
        if state != PhaseState.BLOCKED.value:
            want = {lab for lab in want if not lab.startswith(_REASON_LABEL)}

        self._reconcile_labels(board_id, labels, want)

    def set_blocked_reason(self, entity_id: str, reason: str) -> None:
        """Set the ``blocked-reason:`` label; non-enumerated reason -> ``INVALID_STATE``.

        There is no separate ``INVALID_REASON`` code — a reason outside
        ``BlockedReason`` surfaces the single canonical ``INVALID_STATE``.
        """

        validate_entity_id(entity_id)
        if reason not in _VALID_REASONS:
            raise BackendError(INVALID_STATE, reason)

        board_id = self._require_epic(entity_id)
        labels = self._labels_of(board_id)
        want = {lab for lab in labels if not lab.startswith(_REASON_LABEL)}
        want.add(f"{_REASON_LABEL}{reason}")
        self._reconcile_labels(board_id, labels, want)

    def sync_edges(self, edges: Iterable[DependencyEdge]) -> None:
        """Converge the ``br dep`` set to exactly ``edges`` (add missing, remove stale).

        Not additive-only; no duplicate links. Endpoints are auto-created if
        absent. A re-sync to an already-converged set issues no mutation.
        """

        target = list(edges)
        for edge in target:
            validate_entity_id(edge.from_)
            validate_entity_id(edge.to)

        index = self._epic_index()
        # Want set as board-id pairs (auto-create endpoints first).
        want: Set[Tuple[str, str]] = set()
        for edge in target:
            down = self._ensure_epic(edge.from_, index)
            up = self._ensure_epic(edge.to, index)
            want.add((down, up))

        keyed_ids = set(index.values())
        have = {
            (frm, to)
            for (frm, to) in self._dep_pairs(keyed_ids)
            if frm in keyed_ids and to in keyed_ids
        }
        for pair in want - have:
            self._call(["dep", "add", pair[0], pair[1]])
        for pair in have - want:
            self._call(["dep", "remove", pair[0], pair[1]])

    # -- shared helpers ----------------------------------------------------

    def _require_epic(self, entity_id: str) -> str:
        """Return the board-id for a keyed epic or raise ``INVALID_STATE``."""

        board_id = self._epic_index().get(entity_id)
        if board_id is None:
            raise BackendError(INVALID_STATE, f"unknown entity {entity_id}")
        return board_id

    def _reconcile_labels(
        self, board_id: str, current: Set[str], want: Set[str]
    ) -> None:
        """Converge an epic's labels to ``want`` — add missing, remove stale.

        Idempotent: when ``current == want`` no label op is issued (no churn).
        """

        if current == want:
            return
        for lab in want - current:
            self._call(["label", "add", board_id, lab])
        for lab in current - want:
            self._call(["label", "remove", board_id, lab])


def _label_value(labels: Set[str], prefix: str) -> Optional[str]:
    """Return the value of the first label with ``prefix``, or ``None``."""

    for lab in labels:
        if lab.startswith(prefix):
            return lab[len(prefix):] or None
    return None
