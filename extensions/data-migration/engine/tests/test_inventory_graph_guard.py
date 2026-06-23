"""Build-failing grep guard: no node insertion may bypass the chokepoint.

The typed-node taxonomy is only provable if ``_add_typed_node`` is the *sole* writer
of the internal node container. This guard scans ``graph.py`` source and fails the
build (naming the offending ``line:text``) if any assignment to the node container
(``self._nodes[...] = ...``) occurs outside the body span of ``_add_typed_node``.

Mirrors the source-structure assertion style of ``test_inventory_path_safety.py``.
A positive control (a deliberately offending snippet) proves the guard is not vacuous.
"""

from pathlib import Path

GRAPH_PY = (
    Path(__file__).resolve().parent.parent / "inventory" / "graph.py"
)

# Matches an assignment into the node container, e.g. ``self._nodes[node_id] = ...``.
_NODE_WRITE = "self._nodes["
# The chokepoint method whose body is the only permitted write site.
_CHOKEPOINT_DEF = "def _add_typed_node("


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _find_node_insertions_outside_chokepoint(src: str) -> list[str]:
    """Return ``line:text`` for every node-container write outside ``_add_typed_node``.

    The chokepoint body span runs from the ``def _add_typed_node(`` line until the next
    line at or below the method's ``def`` indentation (i.e. the next sibling def/class
    member or dedent). Any ``self._nodes[...] =`` assignment outside that span is an
    offender.
    """
    lines = src.splitlines()
    # Locate the chokepoint def and its indentation.
    choke_start = None
    choke_indent = 0
    for i, line in enumerate(lines):
        if _CHOKEPOINT_DEF in line:
            choke_start = i
            choke_indent = _indent(line)
            break

    choke_end = len(lines)
    if choke_start is not None:
        # The span ends at the next *sibling member* — a ``def``/``class`` declared at
        # the chokepoint's own indentation. A multi-line signature's closing ``) -> ...:``
        # also sits at that indent, so we must not end on it; only a new def/class member
        # terminates the body span.
        for j in range(choke_start + 1, len(lines)):
            stripped = lines[j].strip()
            if not stripped:
                continue
            if _indent(lines[j]) <= choke_indent and (
                stripped.startswith("def ") or stripped.startswith("class ")
            ):
                choke_end = j
                break

    offenders: list[str] = []
    for i, line in enumerate(lines):
        # A node-container *assignment* (write), not a read like ``self._nodes[x].attr``.
        if _NODE_WRITE in line and "=" in line.split(_NODE_WRITE, 1)[1]:
            inside = (
                choke_start is not None and choke_start <= i < choke_end
            )
            if not inside:
                offenders.append(f"{i + 1}:{line.strip()}")
    return offenders


def test_no_node_insertion_bypasses_the_chokepoint():
    src = GRAPH_PY.read_text(encoding="utf-8")
    offenders = _find_node_insertions_outside_chokepoint(src)
    assert offenders == [], (
        "node insertion outside _add_typed_node chokepoint at: "
        + "; ".join(offenders)
    )


def test_guard_is_not_vacuous_positive_control():
    # A synthetic source where a node write sits OUTSIDE the chokepoint must be caught.
    offending = (
        "    def _add_typed_node(self, node_id, node_type):\n"
        "        self._nodes[node_id] = node_type\n"
        "\n"
        "    def sneaky(self, node_id):\n"
        "        self._nodes[node_id] = 'bypass'\n"
    )
    offenders = _find_node_insertions_outside_chokepoint(offending)
    # Exactly the bypass write (inside ``sneaky``) is flagged; the chokepoint write isn't.
    assert len(offenders) == 1
    assert "bypass" in offenders[0]
    assert offenders[0].startswith("5:")  # the bypass line number in the snippet


def test_guard_allows_write_inside_chokepoint():
    # A synthetic source where the ONLY write is inside the chokepoint must pass clean.
    clean = (
        "    def _add_typed_node(self, node_id, node_type):\n"
        "        self._nodes[node_id] = node_type\n"
        "\n"
        "    def has_node(self, node_id):\n"
        "        return node_id in self._nodes\n"
    )
    assert _find_node_insertions_outside_chokepoint(clean) == []
