"""In-memory fake ``br`` invoker for the beads-adapter tests.

Mirrors the role ``scratch_board.py`` plays for the adev-native adapter: it lets
the beads adapter's conformance + unit tests run with **no real ``br`` on PATH**.
The adapter is constructed with ``BeadsBackend(invoker=FakeBr())`` and every
``br`` call the adapter would shell out is interpreted here against in-memory
dicts instead.

Simulates the real ``br`` 0.1.45 CLI surface the adapter uses (argv is the list
AFTER the leading ``br``); a real-``br`` integration test
(``test_beads_integration.py``) guards against this fake drifting from the tool:

- ``create <title> --type epic [--labels a,b] --silent``  -> create an epic, print its board id
- ``list --type epic --json``                             -> ``{"issues": [{id,title,labels}, ...]}``
- ``list --id <board-id> --json``                         -> the same, filtered to one epic
- ``label add <board-id> <label>``                        -> add a label
- ``label remove <board-id> <label>``                     -> remove a label
- ``dep add <issue> <depends-on>``                        -> add a dependency (issue depends on depends-on)
- ``dep remove <issue> <depends-on>``                     -> remove a dependency
- ``dep list <board-id> --json``                          -> ``[{issue_id, depends_on_id}, ...]`` for that issue

The fake returns a ``CompletedProcess``-like object (``returncode``/``stdout``/
``stderr``) so the adapter parses it exactly as it would parse the real ``br``.
It records every argv in ``call_log`` for observability (the adapter's flag-
injection guard asserts *zero* calls reached the invoker on a rejected id).
"""

from __future__ import annotations

import json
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

    # -- helpers -----------------------------------------------------------

    def _epic_by_id(self, board_id: str) -> dict | None:
        for epic in self.epics.values():
            if epic["id"] == board_id:
                return epic
        return None

    @staticmethod
    def _flag_value(argv: List[str], flag: str) -> str | None:
        if flag in argv:
            i = argv.index(flag)
            if i + 1 < len(argv):
                return argv[i + 1]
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
        if group == "create":
            return self._create(rest)
        if group == "list":
            return self._list(rest)
        if group == "label":
            return self._label(rest)
        if group == "dep":
            return self._dep(rest)
        return FakeResult(returncode=1, stderr=f"unrecognized subcommand '{group}'")

    # -- create (epics) ----------------------------------------------------

    def _create(self, rest: List[str]) -> FakeResult:
        # title is the first positional operand (the adapter passes it first).
        positionals = [a for a in rest if not a.startswith("--")]
        # the value after --type / --labels are flag values, not the title
        skip = set()
        for flag in ("--type", "--labels"):
            v = self._flag_value(rest, flag)
            if v is not None:
                skip.add(v)
        positionals = [p for p in positionals if p not in skip]
        if not positionals:
            return FakeResult(returncode=1, stderr="create needs a title")
        title = positionals[0]
        labels = set()
        csv = self._flag_value(rest, "--labels")
        if csv:
            labels = {x for x in csv.split(",") if x}
        if title in self.epics:  # idempotent at the fake layer too
            return FakeResult(stdout=self.epics[title]["id"])
        board_id = f"e{self._next_id}"
        self._next_id += 1
        self.epics[title] = {"id": board_id, "title": title, "labels": labels}
        return FakeResult(stdout=board_id)

    # -- list (epics, --json) ----------------------------------------------

    def _list(self, rest: List[str]) -> FakeResult:
        issues = list(self.epics.values())
        want_id = self._flag_value(rest, "--id")
        if want_id is not None:
            issues = [e for e in issues if e["id"] == want_id]
        payload = {
            "issues": [
                {"id": e["id"], "title": e["title"], "labels": sorted(e["labels"])}
                for e in issues
            ]
        }
        return FakeResult(stdout=json.dumps(payload))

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
        return FakeResult(returncode=1, stderr=f"unrecognized label sub '{sub}'")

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
            board_id = args[0]
            rows = [
                {"issue_id": down, "depends_on_id": up}
                for (down, up) in sorted(self.deps)
                if down == board_id
            ]
            return FakeResult(stdout=json.dumps(rows))
        return FakeResult(returncode=1, stderr=f"unrecognized dep sub '{sub}'")
