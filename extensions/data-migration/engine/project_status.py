"""``project_status`` CLI: project lifecycle-derived status + edges onto a backend.

This is the engine's only write path to a task backend. It wraps
``backend_projection.project``: derive each entity's ``(phase, state, reason?)`` and the
``depends_on`` edge set from the lifecycle log + contract, diff against the backend's
current view, and emit only the changed ``StatusSink`` mutations
(``upsert_status`` / ``set_blocked_reason`` / ``sync_edges``). Projection is one-way and
idempotent — the lifecycle log is never mutated (it is read-only here).

Backend resolution goes through ``backends.factory.resolve_backend`` (one adapter
instance serving both the ``EntitySource`` read and the ``StatusSink`` write), so the CLI
never names a concrete backend (constitution Principle 3).

Exit-code convention (engine-wide): success → 0 with a JSON summary on stdout. Named
hard faults fail fast exit 2 with ``CODE:message`` on stderr and **no partial output**:

* ``PATH_ESCAPE`` — a contract/log path escaping the project root (screened before read).
* ``STATUS_SINK_UNAVAILABLE`` — the resolved adapter does not satisfy the ``StatusSink``
  role (no projection target).
* ``BACKEND_PROJECTION_ERROR:<entity-or-edge>`` — a runtime ``StatusSink`` call failed;
  only the entity/edge key + the sink error *code/type* is surfaced, never the backend's
  raw exception message (which may carry connection/credential detail — Principle 4/6).
* ``UNKNOWN_BACKEND:<name>`` — an unrecognized ``--backend`` (from the factory).

``--dry-run`` computes the diff and prints the would-be-mutation summary but issues zero
``StatusSink`` writes (constitution Coding Standards: "a ``--dry-run`` that writes
nothing").

Usage::

    python project_status.py [--project-root .] \\
        [--contract contracts/migration-phases.yaml] \\
        [--log-dir .context-index/lifecycle-state] [--backend fake] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

import backend_projection as bp
import probe_phase
from backends.errors import STATUS_SINK_UNAVAILABLE, BackendError
from backends.factory import resolve_backend
from backends.roles import StatusSink
from lifecycle_errors import LifecycleError
from path_safety import PathEscape
from phase_contract import load_contract
from phase_contract_errors import ContractError

DEFAULT_LOG_DIR = ".context-index/lifecycle-state"


def _make_probe(probe_timeout: float):
    """Build the default phase-reached probe backed by ``probe_phase``.

    Returns a callable ``probe(project_root, log_dir, contract, entity_id, phase) -> bool``
    that runs the phase's declared source-of-truth probe (``shell=False``). A phase with
    no probe (``kind: none`` / absent) is undeterminable and treated as **not reached** —
    so the entity stays ``in-progress`` rather than being falsely marked ``done``. The
    ``P_UNKNOWN`` sentinel (no events yet) is never reached.
    """

    def probe(project_root, log_dir, contract, entity_id, phase):
        if phase == bp.dg.P_UNKNOWN or ":" not in entity_id:
            return False
        entity_type, slug = entity_id.split(":", 1)
        try:
            phase_def = probe_phase._find_phase(contract, entity_type, phase)
        except LifecycleError:
            return False  # unknown phase for this type: not reached
        probe_spec = phase_def.get("probe")
        if not isinstance(probe_spec, dict) or probe_spec.get("kind") in (None, "none"):
            return False  # not-probeable -> not reached (in-progress)
        reached_when = probe_spec.get("reached_when") or "exit_zero"
        command = probe_phase._substitute(
            probe_spec["command"], entity_id, slug, entity_type
        )
        try:
            result = subprocess.run(
                command,
                shell=False,  # SEC-DR-1: never via a shell
                capture_output=True,
                timeout=probe_timeout,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError):
            return False  # a probe that cannot run has not been shown reached
        return probe_phase._reached_from_result(reached_when, result)

    return probe


def _resolve_adapter(args, source, sink):
    """Return ``(source, sink)``, resolving from ``--backend`` when not injected.

    A single adapter instance serves both roles. When nothing is injected, the factory
    resolves one adapter for both. When a ``source`` is injected but no ``sink``, the
    injected adapter is used as the sink (the same instance serves both roles) — it is
    **not** silently replaced by a freshly resolved backend. When the resulting ``sink``
    does not satisfy the ``StatusSink`` Protocol, fail fast with
    ``STATUS_SINK_UNAVAILABLE`` (exit 2) — there is no projection target.
    """
    if source is None and sink is None:
        adapter = resolve_backend(
            {"backend": args.backend, "project_root": args.project_root}
        )
        source = adapter
        sink = adapter
    elif sink is None:
        # A source was injected; reuse it as the sink (one adapter, both roles).
        sink = source
    elif source is None:
        source = sink
    if not isinstance(sink, StatusSink):
        raise BackendError(STATUS_SINK_UNAVAILABLE, args.backend)
    return source, sink


def run(args: argparse.Namespace, *, source=None, sink=None) -> int:
    """Execute one ``project_status`` invocation. Returns the process exit code.

    Reads the contract (screening the path → ``PathEscape``), resolves the backend,
    projects the lifecycle-derived view, and prints a JSON summary of the mutation
    counts. ``--dry-run`` short-circuits all ``StatusSink`` writes. Named faults raise
    and are mapped by :func:`main`; on a ``StatusSink`` failure the lifecycle log is
    left byte-unchanged (this CLI never writes it).
    """
    contract = load_contract(args.project_root, args.contract)  # screens path (PathEscape)
    gate_phase = (contract.get("dependencies") or {}).get(
        "default_required_upstream_phase"
    )
    src, snk = _resolve_adapter(args, source, sink)
    probe = _make_probe(args.probe_timeout)

    if args.dry_run:
        # Compute the diff against the live backend view but issue zero writes.
        desired = bp.derive_desired_status(
            contract, src, args.project_root, args.log_dir, gate_phase, probe=probe
        )
        current = bp._current_status(src)
        status_changes = sum(
            1
            for eid, want in desired.items()
            if (
                current.get(eid, (None, None, None))[0],
                current.get(eid, (None, None, None))[1],
                current.get(eid, (None, None, None))[2],
            )
            != (
                want.phase,
                want.state,
                want.reason if want.state == "blocked" else None,
            )
        )
        blocked_changes = sum(
            1
            for eid, want in desired.items()
            if want.state == "blocked"
            and (
                current.get(eid, (None, None, None))[0],
                current.get(eid, (None, None, None))[1],
                current.get(eid, (None, None, None))[2],
            )
            != (want.phase, want.state, want.reason)
        )
        desired_edges = bp.derive_desired_edges(src)
        cur_edges = bp._current_edges(src)
        edge_syncs = 0 if desired_edges == cur_edges else 1
        summary = {
            "status_upserts": status_changes,
            "blocked_reasons": blocked_changes,
            "edge_syncs": edge_syncs,
            "dry_run": True,
        }
        print(json.dumps(summary))
        return 0

    result = bp.project(
        contract, src, snk, args.project_root, args.log_dir, gate_phase, probe=probe
    )
    print(
        json.dumps(
            {
                "status_upserts": result.status_upserts,
                "blocked_reasons": result.blocked_reasons,
                "edge_syncs": result.edge_syncs,
                "dry_run": False,
            }
        )
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="project_status",
        description="Project lifecycle-derived phase status + depends_on edges onto a backend.",
    )
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--contract", default=None)
    parser.add_argument("--log-dir", dest="log_dir", default=DEFAULT_LOG_DIR)
    parser.add_argument("--backend", default="fake")
    parser.add_argument(
        "--dry-run",
        dest="dry_run",
        action="store_true",
        help="compute the diff and print the summary but issue no backend writes",
    )
    parser.add_argument(
        "--probe-timeout",
        dest="probe_timeout",
        type=float,
        default=probe_phase.DEFAULT_PROBE_TIMEOUT,
        help="wall-clock timeout in seconds for each phase-reached probe (default 30)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse ``argv`` and run ``project_status``. Returns the process exit code."""
    args = _build_parser().parse_args(argv)
    try:
        return run(args)
    except (LifecycleError, PathEscape, ContractError, BackendError) as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
