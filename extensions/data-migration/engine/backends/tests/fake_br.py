"""In-memory fake ``br`` invoker for the beads-adapter tests.

Mirrors the role ``scratch_board.py`` plays for the adev-native adapter: it lets
the beads adapter's conformance + unit tests run with **no real ``br`` on PATH**.
The adapter is constructed with ``BeadsBackend(invoker=FakeBr())`` and every
``br`` call the adapter would shell out is interpreted here against in-memory
dicts instead.

Modelled state:

- ``epics``     : title -> {"id": <board-id>, "title": <title>, "labels": set()}
- ``deps``      : set of ``(from_id, to_id)`` pairs (downstream depends on upstream)

Supported argv subcommands (argv is the list AFTER the leading ``br``):

- ``epic add <title>``                      -> create an epic, print its id
- ``epic list``                             -> one ``<id>\t<title>`` line per epic
- ``label add <epic-id> <label>``           -> add a label to an epic
- ``label remove <epic-id> <label>``        -> remove a label from an epic
- ``label list <epic-id>``                  -> one label per line
- ``dep add <from-id> <to-id>``             -> add a dependency edge
- ``dep remove <from-id> <to-id>``          -> remove a dependency edge
- ``dep list``                              -> one ``<from-id>\t<to-id>`` line per edge

The fake returns a ``CompletedProcess``-like object (``returncode``/``stdout``/
``stderr``) so the adapter parses it exactly as it would parse the real ``br``.
It records every argv in ``call_log`` for observability (the adapter's flag-
injection guard asserts *zero* calls reached the invoker on a rejected id).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple


@dataclass
class FakeResult:
    """A minimal ``subprocess.CompletedProcess`` stand-in."""

    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


@dataclass
class FakeBr:
    """An in-memory ``br`` invoker the beads adapter can be constructed over.

    Call it like the real invoker: ``invoker(argv: list[str]) -> FakeResult``.
    The leading ``br`` is NOT part of ``argv`` (the adapter passes only the
    subcommand + operands, exactly as the real invoker prepends ``br``).
    """

    epics: Dict[str, dict] = field(default_factory=dict)
    deps: Set[Tuple[str, str]] = field(default_factory=set)
    call_log: List[List[str]] = field(default_factory=list)
    _next_id: int = 1
    # When True, the next invocation returns a non-zero result (to exercise the
    # adapter's BACKEND_PROJECTION_ERROR mapping). Reset after one use.
    fail_next: bool = False
    fail_next_stderr: str = "boom"

    # -- id helpers --------------------------------------------------------

    def _epic_by_id(self, board_id: str) -> dict | None:
        for epic in self.epics.values():
            if epic["id"] == board_id:
                return epic
        return None

    # -- the callable invoker seam ----------------------------------------

    def __call__(self, argv: List[str]) -> FakeResult:
        self.call_log.append(list(argv))

        if self.fail_next:
            self.fail_next = False
            return FakeResult(returncode=1, stdout="", stderr=self.fail_next_stderr)

        if not argv:
            return FakeResult(returncode=1, stderr="empty argv")

        group, *rest = argv

        if group == "epic":
            return self._epic(rest)
        if group == "label":
            return self._label(rest)
        if group == "dep":
            return self._dep(rest)
        return FakeResult(returncode=1, stderr=f"unknown group {group}")

    # -- epic --------------------------------------------------------------

    def _epic(self, rest: List[str]) -> FakeResult:
        if not rest:
            return FakeResult(returncode=1, stderr="epic needs a subcommand")
        sub, *args = rest
        if sub == "add":
            title = args[0]
            if title in self.epics:
                # Idempotent at the fake layer too — return the existing id.
                return FakeResult(stdout=self.epics[title]["id"])
            board_id = f"e{self._next_id}"
            self._next_id += 1
            self.epics[title] = {"id": board_id, "title": title, "labels": set()}
            return FakeResult(stdout=board_id)
        if sub == "list":
            lines = [f"{e['id']}\t{e['title']}" for e in self.epics.values()]
            return FakeResult(stdout="\n".join(lines))
        return FakeResult(returncode=1, stderr=f"unknown epic sub {sub}")

    # -- label -------------------------------------------------------------

    def _label(self, rest: List[str]) -> FakeResult:
        if not rest:
            return FakeResult(returncode=1, stderr="label needs a subcommand")
        sub, *args = rest
        if sub in ("add", "remove"):
            board_id, label = args[0], args[1]
            epic = self._epic_by_id(board_id)
            if epic is None:
                return FakeResult(returncode=1, stderr=f"no epic {board_id}")
            if sub == "add":
                epic["labels"].add(label)
            else:
                epic["labels"].discard(label)
            return FakeResult()
        if sub == "list":
            board_id = args[0]
            epic = self._epic_by_id(board_id)
            if epic is None:
                return FakeResult(returncode=1, stderr=f"no epic {board_id}")
            return FakeResult(stdout="\n".join(sorted(epic["labels"])))
        return FakeResult(returncode=1, stderr=f"unknown label sub {sub}")

    # -- dep ---------------------------------------------------------------

    def _dep(self, rest: List[str]) -> FakeResult:
        if not rest:
            return FakeResult(returncode=1, stderr="dep needs a subcommand")
        sub, *args = rest
        if sub == "add":
            self.deps.add((args[0], args[1]))
            return FakeResult()
        if sub == "remove":
            self.deps.discard((args[0], args[1]))
            return FakeResult()
        if sub == "list":
            lines = [f"{a}\t{b}" for (a, b) in sorted(self.deps)]
            return FakeResult(stdout="\n".join(lines))
        return FakeResult(returncode=1, stderr=f"unknown dep sub {sub}")
