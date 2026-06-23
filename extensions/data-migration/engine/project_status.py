"""``project_status`` CLI: project lifecycle-derived status + edges onto a backend.

This is the engine's only write path to a task backend. It wraps
``backend_projection.project``: derive each entity's ``(phase, state, reason?)`` and the
``depends_on`` edge set from the **inventory store** (the system of record, via
``InventoryStoreSource`` over ``--store-dir``) + the lifecycle log + contract, diff that
desired view against the **task backend's** current view, and emit only the changed
``StatusSink`` mutations (``upsert_status`` / ``set_blocked_reason`` / ``sync_edges``).
Projection is one-way and idempotent — the lifecycle log is never mutated (read-only).

Two distinct sources (spec Acceptance Criterion 3): the *desired* set reads the
inventory store; the *current* view reads the task backend. Backend resolution goes
through ``backends.factory.resolve_backend`` (the adapter serves the current-view
``EntitySource`` read and the ``StatusSink`` write), so the CLI never names a concrete
backend (constitution Principle 3). The store is read only via the ``InventoryStore`` API
(through ``InventoryStoreSource``), so the access-surface guard stays green.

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
        [--log-dir .context-index/migration-state] \\
        [--store-dir inventory] [--backend fake] [--dry-run]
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
from inventory.errors import StoreError
from inventory.source import InventoryStoreSource
from lifecycle_errors import LifecycleError
from lifecycle_log import DEFAULT_LOG_DIR
from path_safety import PathEscape
from phase_contract import load_contract
from phase_contract_errors import ContractError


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
    """Return ``(desired_source, current_source, sink)`` for the two-source projection.

    The *desired* set comes from the inventory store; the *current* view + the
    ``StatusSink`` write target come from the task backend. Resolution:

    * ``desired_source`` — the injected ``source`` (tests) or, by default, an
      :class:`InventoryStoreSource` over ``--store-dir`` (the store is the system of
      record for topology — Principle 3). Never the task backend.
    * ``current_source`` / ``sink`` — the injected ``sink`` (tests) or a freshly
      resolved task-backend adapter (one instance serves the current-view read and the
      status write). When a ``source`` is injected but no ``sink``, the injected adapter
      doubles as the current source + sink (preserving the single-injection test seam).

    The desired source is NEVER silently swapped for the backend, and the backend is
    NEVER used as the desired topology source — keeping the two sources distinct so the
    idempotency diff compares store-truth against backend-present-state. When the
    resulting ``sink`` does not satisfy the ``StatusSink`` Protocol, fail fast with
    ``STATUS_SINK_UNAVAILABLE`` (exit 2) — there is no projection target.
    """
    # Resolve the desired (store) source.
    if source is not None:
        desired_source = source
    else:
        desired_source = InventoryStoreSource(args.project_root, args.store_dir)

    # Resolve the current-view source + sink (the task backend).
    if sink is not None:
        current_source = sink
    elif source is not None:
        # Only a source was injected: reuse it as the current source + sink.
        current_source = source
    else:
        current_source = resolve_backend(
            {"backend": args.backend, "project_root": args.project_root}
        )

    if not isinstance(current_source, StatusSink):
        raise BackendError(STATUS_SINK_UNAVAILABLE, args.backend)
    return desired_source, current_source, current_source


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
    desired_src, current_src, snk = _resolve_adapter(args, source, sink)
    probe = _make_probe(args.probe_timeout)

    if args.dry_run:
        # Compute the diff: desired from the store, current from the backend. Zero writes.
        desired = bp.derive_desired_status(
            contract, desired_src, args.project_root, args.log_dir, gate_phase, probe=probe
        )
        current = bp._current_status(current_src)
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
        desired_edges = bp.derive_desired_edges(desired_src)
        cur_edges = bp._current_edges(current_src)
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
        contract,
        desired_src,
        current_src,
        snk,
        args.project_root,
        args.log_dir,
        gate_phase,
        probe=probe,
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
    parser.add_argument("--store-dir", dest="store_dir", default="inventory")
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
    except (LifecycleError, PathEscape, ContractError, BackendError, StoreError) as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
