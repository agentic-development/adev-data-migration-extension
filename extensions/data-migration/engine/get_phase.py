"""``get_phase`` CLI: the entity-filtered current-phase read.

Resolves an entity's current phase purely from disk: the ``to`` of its last
``phase_transition`` event, or ``P_UNKNOWN`` when the entity has no events. Read-only —
performs no writes (constitution: ``get_phase`` recomputes from the log every call).

Tolerated faults are counted and surfaced: a malformed *historical* line is reported in
a counted ``skipped[]`` with a stderr warning, and the read still exits 0. A malformed
line in the resolved-last position escalates to ``LOG_LAST_LINE_CORRUPT`` (exit 2).

Usage::

    python get_phase.py --entity <entity_type>:<slug> \\
        [--project-root .] [--log-dir .context-index/lifecycle-state]
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from lifecycle_errors import LifecycleError
from lifecycle_log import iter_events, last_transition
from path_safety import PathEscape

DEFAULT_LOG_DIR = ".context-index/lifecycle-state"
P_UNKNOWN = "P_UNKNOWN"


def run(args: argparse.Namespace) -> int:
    """Execute one ``get_phase`` invocation. Returns the process exit code."""
    entity = args.entity
    slug = entity.split(":", 1)[1] if ":" in entity else entity
    log_path = os.path.join(args.log_dir, f"{slug}.jsonl")

    # iter_events screens the path (PathEscape) and counts malformed historical lines;
    # last_transition escalates a malformed resolved-last line to LOG_LAST_LINE_CORRUPT.
    _, skipped = iter_events(args.project_root, log_path, entity)
    last = last_transition(args.project_root, log_path, entity)
    phase = last["to"] if last is not None else P_UNKNOWN

    summary = {
        "entity": entity,
        "phase": phase,
        "skipped": skipped,
        "log": log_path,
    }
    print(json.dumps(summary))
    if skipped:
        print(
            f"warning: skipped {len(skipped)} malformed line(s) in {log_path}: {skipped}",
            file=sys.stderr,
        )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="get_phase", description="Read an entity's current phase from the lifecycle log."
    )
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--log-dir", dest="log_dir", default=DEFAULT_LOG_DIR)
    parser.add_argument("--entity", required=True, help="<entity_type>:<slug>")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse ``argv`` and run ``get_phase``. Returns the process exit code."""
    args = _build_parser().parse_args(argv)
    try:
        return run(args)
    except (LifecycleError, PathEscape) as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
