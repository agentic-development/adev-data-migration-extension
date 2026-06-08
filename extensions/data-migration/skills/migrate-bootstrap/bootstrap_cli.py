"""bootstrap_cli — wire the bootstrap drivers and run ``migrate-bootstrap``.

Closes the wiring gap: a consumer declares **where** their enumerate + lineage
drivers and task backend live, in a ``bootstrap:`` block in the charter's YAML
frontmatter:

    ---
    status: draft
    bootstrap:
      enumerate_driver: "migration_drivers.dbt_drivers:make_enumerate_driver"
      lineage_driver:   "migration_drivers.dbt_drivers:make_lineage_driver"
      backend: { backend: beads }
    ---

Each driver ref is ``"module:function"`` naming a **zero-arg factory** that
returns the driver callable (matching the ``make_*_driver()`` convention). The
factory's module must be importable (the consumer's ``migration_drivers/``
package on ``PYTHONPATH``). This module loads that config, resolves the refs to
callables, resolves the backend ``EntityRegistrar``, and runs the pipeline via
``bootstrap.run_bootstrap`` — the one place a real project gets wired.

Unlike ``bootstrap.py`` (stdlib-only), this loader parses YAML frontmatter, so it
uses PyYAML (the engine's single declared dependency).
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

import yaml

import bootstrap
from path_safety import safe_resolve

# A driver ref is exactly ``<module>:<function>`` — a dotted module path, one
# colon, then an identifier. No path separators or whitespace.
_REF_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$")
_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---", re.DOTALL)


class DriverUnresolved(bootstrap.BootstrapError):
    """A driver ref is well-formed but its module/function cannot be imported."""

    code = "DRIVER_UNRESOLVED"


class CharterPathEscape(bootstrap.BootstrapError):
    """The charter path escapes the project root."""

    code = "PATH_ESCAPE"


def resolve_callable(ref: str) -> Callable[..., Any]:
    """Resolve a ``"module:function"`` driver-factory ref to the callable.

    Raises :class:`bootstrap.ConfigIncomplete` (``CONFIG_INCOMPLETE``) on a
    malformed ref, :class:`DriverUnresolved` (``DRIVER_UNRESOLVED``) if the
    module/function cannot be imported.
    """
    if not isinstance(ref, str) or not _REF_RE.match(ref):
        raise bootstrap.ConfigIncomplete(
            f"invalid driver ref (want 'module:function'): {ref!r}"[:160]
        )
    module_name, func_name = ref.split(":", 1)
    try:
        module = importlib.import_module(module_name)
        return getattr(module, func_name)
    except (ImportError, AttributeError) as exc:
        raise DriverUnresolved(f"cannot import {ref!r}: {exc}"[:200]) from exc


def load_charter_bootstrap_config(project_root: str, charter_rel: str) -> Dict[str, Any]:
    """Read the ``bootstrap:`` block from a charter's frontmatter.

    Returns the mapping ``bootstrap.resolve_config`` consumes —
    ``{charter, enumerate_driver, lineage_driver, backend}`` — with ``charter``
    derived from the charter's feature-dir name when not set explicitly. Raises
    :class:`bootstrap.ConfigIncomplete` if the charter has no ``bootstrap:`` block,
    :class:`CharterPathEscape` if the path escapes the project root.
    """
    try:
        abs_charter = safe_resolve(project_root, charter_rel)
    except Exception as exc:  # path_safety raises on .. / abs / symlink escape
        raise CharterPathEscape(str(charter_rel)[:128]) from exc

    text = Path(abs_charter).read_text(encoding="utf-8")
    match = _FRONTMATTER_RE.match(text)
    front = yaml.safe_load(match.group(1)) if match else None
    block = front.get("bootstrap") if isinstance(front, Mapping) else None
    if not isinstance(block, Mapping):
        raise bootstrap.ConfigIncomplete(
            f"charter has no 'bootstrap:' frontmatter block: {charter_rel}"
        )

    cfg: Dict[str, Any] = dict(block)
    # Derive the charter name from the feature dir (…/features/<name>/charter.md)
    # unless the block sets it explicitly.
    cfg.setdefault("charter", Path(charter_rel).resolve().parent.name)
    return cfg


def _backend_with_project_root(backend: Mapping[str, Any], project_root: str) -> Dict[str, Any]:
    """Inject the resolved ``project_root`` into the backend config if absent.

    The ``adev-native`` backend needs the consumer's project root, but a static
    charter ``bootstrap:`` block can't encode a machine-specific path — so the CLI
    supplies it from ``--project-root``. Backends that ignore it (``fake``,
    ``beads``) are unaffected. An explicit value in the charter is never overridden.
    """
    out = dict(backend)
    out.setdefault("project_root", str(Path(project_root).resolve()))
    return out


def _parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="migrate-bootstrap")
    p.add_argument("--charter", required=True,
                   help="path to the charter.md whose 'bootstrap:' block wires the drivers")
    p.add_argument("--project-root", default=".")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--pipelines", default=None, help="comma-separated entity-slug subset")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--graph-only", action="store_true")
    return p.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Load the charter's bootstrap config, wire the drivers, run the pipeline."""
    args = _parse_args(argv)
    try:
        raw = load_charter_bootstrap_config(args.project_root, args.charter)
        cfg = bootstrap.resolve_config(raw)
        enumerate_driver = resolve_callable(cfg.enumerate_driver)()
        lineage_driver = resolve_callable(cfg.lineage_driver)()
        # Inject --project-root into the backend config (adev-native needs it)
        # without mutating the frozen BootstrapConfig.
        registrar = bootstrap.resolve_registrar(
            cfg,
            _resolve=lambda backend: bootstrap.resolve_backend(
                _backend_with_project_root(backend, args.project_root)
            ),
        )
        pipelines: Optional[List[str]] = (
            [s for s in args.pipelines.split(",") if s] if args.pipelines else None
        )
        summary = bootstrap.run_bootstrap(
            cfg,
            enumerate_driver=enumerate_driver,
            lineage_driver=lineage_driver,
            registrar=registrar,
            limit=args.limit,
            pipelines=pipelines,
            dry_run=args.dry_run,
            graph_only=args.graph_only,
        )
    except bootstrap.BootstrapError as err:
        print(str(err), file=sys.stderr)
        return err.exit_code
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
