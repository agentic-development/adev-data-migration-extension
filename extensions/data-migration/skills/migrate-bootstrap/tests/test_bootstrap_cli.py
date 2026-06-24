"""Tests for bootstrap_cli — the charter-config loader + driver-ref resolver + CLI.

Closes the wiring gap: a consumer declares the enumerate/lineage drivers + the
backend in the charter's ``bootstrap:`` frontmatter block, and `/migrate-bootstrap`
resolves the ``module:function`` factory refs to callables and runs the pipeline.
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

import bootstrap
import bootstrap_cli


# -- resolve_callable: "module:function" factory ref -> callable --------------

def test_resolve_callable_imports_factory(tmp_path, monkeypatch):
    (tmp_path / "drv.py").write_text(
        "def make_enum():\n    return lambda cfg: ['ok']\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    factory = bootstrap_cli.resolve_callable("drv:make_enum")
    assert callable(factory)
    assert factory()(None) == ["ok"]


@pytest.mark.parametrize("bad", ["no_colon", "too:many:colons", "", ":nofunc", "mod:"])
def test_resolve_callable_rejects_malformed_ref(bad):
    with pytest.raises(bootstrap.BootstrapError) as exc:
        bootstrap_cli.resolve_callable(bad)
    assert exc.value.code == bootstrap.CONFIG_INCOMPLETE


def test_resolve_callable_unimportable(monkeypatch):
    with pytest.raises(bootstrap.BootstrapError):
        bootstrap_cli.resolve_callable("no_such_module_xyz:make_enum")


# -- load the bootstrap config from the charter frontmatter -------------------

def _write_charter(root: Path, body: str) -> str:
    rel = ".context-index/specs/features/mig/charter.md"
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body)
    return rel


def test_load_charter_bootstrap_config(tmp_path):
    rel = _write_charter(tmp_path, textwrap.dedent("""\
        ---
        status: draft
        bootstrap:
          enumerate_driver: "migration_drivers.dbt:make_enumerate_driver"
          lineage_driver: "migration_drivers.dbt:make_lineage_driver"
          backend: { backend: beads }
        ---
        # Migration Charter: mig
    """))
    cfg = bootstrap_cli.load_charter_bootstrap_config(str(tmp_path), rel)
    assert cfg["enumerate_driver"] == "migration_drivers.dbt:make_enumerate_driver"
    assert cfg["lineage_driver"] == "migration_drivers.dbt:make_lineage_driver"
    assert cfg["backend"] == {"backend": "beads"}
    # charter name derived from the feature dir when not explicit
    assert cfg["charter"] == "mig"


def test_load_charter_missing_bootstrap_block(tmp_path):
    rel = _write_charter(tmp_path, "---\nstatus: draft\n---\n# no bootstrap block\n")
    with pytest.raises(bootstrap.ConfigIncomplete) as exc:
        bootstrap_cli.load_charter_bootstrap_config(str(tmp_path), rel)
    assert exc.value.code == bootstrap.CONFIG_INCOMPLETE


def test_load_charter_path_escape_rejected(tmp_path):
    with pytest.raises(bootstrap.BootstrapError):
        bootstrap_cli.load_charter_bootstrap_config(str(tmp_path), "../../etc/passwd")


# -- project_root injection (adev-native needs it; static charter can't encode) --

def test_backend_project_root_injected_when_absent():
    out = bootstrap_cli._backend_with_project_root({"backend": "adev-native"}, "/tmp/consumer")
    assert out["backend"] == "adev-native"
    assert out["project_root"] == str(Path("/tmp/consumer").resolve())


def test_backend_explicit_project_root_not_overridden():
    out = bootstrap_cli._backend_with_project_root(
        {"backend": "adev-native", "project_root": "/keep/me"}, "/tmp/other")
    assert out["project_root"] == "/keep/me"


# -- end-to-end: main() wires drivers from the charter and runs bootstrap -----

def test_main_end_to_end_registers(tmp_path, monkeypatch, capsys):
    # A consumer project: a charter + an importable migration_drivers package.
    pkg = tmp_path / "migration_drivers"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "dbt.py").write_text(textwrap.dedent("""\
        from backends.types import EntityRecord
        def make_enumerate_driver():
            def _e(_cfg):
                return [EntityRecord(id="dbt_model:a", entity_type="dbt_model", upstreams=[]),
                        EntityRecord(id="dbt_model:b", entity_type="dbt_model", upstreams=[])]
            return _e
        def make_lineage_driver():
            def _l(entity):
                return ["dbt_model:a"] if entity.id == "dbt_model:b" else []
            return _l
    """))
    rel = _write_charter(tmp_path, textwrap.dedent("""\
        ---
        status: draft
        bootstrap:
          enumerate_driver: "migration_drivers.dbt:make_enumerate_driver"
          lineage_driver: "migration_drivers.dbt:make_lineage_driver"
          backend: { backend: fake }
        ---
        # Migration Charter: mig
    """))
    monkeypatch.syspath_prepend(str(tmp_path))
    rc = bootstrap_cli.main(["--charter", rel, "--project-root", str(tmp_path)])
    assert rc == 0
    summary = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert summary["registered"] == 2
    assert summary["edges"] == 1
    assert summary["charter"] == "mig"


# -- store wiring: CLI constructs the InventoryStore and threads it -----------


def _write_drivers_pkg(tmp_path):
    pkg = tmp_path / "migration_drivers"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "dbt.py").write_text(textwrap.dedent("""\
        from backends.types import EntityRecord
        def make_enumerate_driver():
            def _e(_cfg):
                return [EntityRecord(id="dbt_model:a", entity_type="dbt_model", upstreams=[]),
                        EntityRecord(id="dbt_model:b", entity_type="dbt_model", upstreams=[])]
            return _e
        def make_lineage_driver():
            def _l(entity):
                return ["dbt_model:a"] if entity.id == "dbt_model:b" else []
            return _l
    """))


def _write_store_charter(tmp_path, backend="fake"):
    return _write_charter(tmp_path, textwrap.dedent(f"""\
        ---
        status: draft
        bootstrap:
          enumerate_driver: "migration_drivers.dbt:make_enumerate_driver"
          lineage_driver: "migration_drivers.dbt:make_lineage_driver"
          backend: {{ backend: {backend} }}
        ---
        # Migration Charter: mig
    """))


def test_main_populates_inventory_store_from_config_dir(tmp_path, monkeypatch, capsys):
    _write_drivers_pkg(tmp_path)
    rel = _write_store_charter(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    rc = bootstrap_cli.main(["--charter", rel, "--project-root", str(tmp_path)])
    assert rc == 0
    # The store landed under the default 'inventory/' dir (a root descendant).
    jsonl = tmp_path / "inventory" / "inventory.jsonl"
    assert jsonl.exists()
    lines = [line for line in jsonl.read_text().splitlines() if line]
    assert len(lines) == 2  # both carried entities
    summary = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert summary["store"]["created"] == 2


def test_main_dry_run_writes_no_store(tmp_path, monkeypatch, capsys):
    _write_drivers_pkg(tmp_path)
    rel = _write_store_charter(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    rc = bootstrap_cli.main(
        ["--charter", rel, "--project-root", str(tmp_path), "--dry-run"]
    )
    assert rc == 0
    assert not (tmp_path / "inventory" / "inventory.jsonl").exists()
    summary = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert summary["dry_run"] is True
    assert summary["store"]["created"] == 2  # intended writes reported


def test_main_store_path_escape_exits_two(tmp_path, monkeypatch, capsys):
    _write_drivers_pkg(tmp_path)
    rel = _write_charter(tmp_path, textwrap.dedent("""\
        ---
        status: draft
        bootstrap:
          enumerate_driver: "migration_drivers.dbt:make_enumerate_driver"
          lineage_driver: "migration_drivers.dbt:make_lineage_driver"
          backend: { backend: fake }
          store_dir: "../escape"
        ---
        # Migration Charter: mig
    """))
    monkeypatch.syspath_prepend(str(tmp_path))
    rc = bootstrap_cli.main(["--charter", rel, "--project-root", str(tmp_path)])
    assert rc == 2
    assert "PATH_ESCAPE" in capsys.readouterr().err


# -- board-isolation guard: refuse adev-native + a pipeline driver ------------
#
# adev-native stores the migration registry on the project's own task board; a
# pipeline-kind driver runs the adev lifecycle, whose whole-file tasks.json rewrite
# lost-updates the migration epics (observed in the dogfood e2e). Unlike the
# append-only log collision, this is real data loss — so the guard is a HARD fail.

def _write_contract(root: Path, *, pipeline: bool, rel: str = "contracts/migration-phases.yaml") -> str:
    model_kind = "pipeline" if pipeline else "cli"
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        "schema: migration-phases@1\n"
        "entity_types:\n"
        "  dbt_model:\n"
        "    phases:\n"
        f"      - name: MODEL\n"
        f"        driver: {{name: model, kind: {model_kind}, command: ['adev','build','{{entity}}']}}\n"
        "      - name: BUILD\n"
        "        driver: {name: build, kind: cli, command: ['dbt','run','{slug}']}\n"
        "dependencies:\n"
        "  default_required_upstream_phase: BUILD\n",
        encoding="utf-8",
    )
    return rel


def _cfg(backend: dict) -> "bootstrap.BootstrapConfig":
    return bootstrap.BootstrapConfig(
        charter="mig", enumerate_driver="d:e", lineage_driver="d:l", backend=backend,
    )


def test_guard_rejects_adev_native_with_pipeline_driver(tmp_path):
    rel = _write_contract(tmp_path, pipeline=True)
    with pytest.raises(bootstrap_cli.BackendSharesAdevBoard) as exc:
        bootstrap_cli._guard_board_isolation(
            _cfg({"backend": "adev-native"}), str(tmp_path), rel)
    assert exc.value.code == "BACKEND_SHARES_ADEV_BOARD"
    assert exc.value.exit_code == 2


def test_guard_allows_isolated_backend_with_pipeline_driver(tmp_path):
    # beads/fake are separate stores — a pipeline driver can never clobber them.
    rel = _write_contract(tmp_path, pipeline=True)
    for backend in ({"backend": "beads"}, {"backend": "fake"}):
        bootstrap_cli._guard_board_isolation(_cfg(backend), str(tmp_path), rel)  # no raise


def test_guard_allows_adev_native_without_pipeline_driver(tmp_path):
    # adev-native is safe when no phase runs the adev lifecycle (all cli drivers).
    rel = _write_contract(tmp_path, pipeline=False)
    bootstrap_cli._guard_board_isolation(
        _cfg({"backend": "adev-native"}), str(tmp_path), rel)  # no raise


def test_guard_warns_visibly_when_contract_unreadable(tmp_path):
    # adev-native + no contract: can't confirm pipeline drivers -> warn, never silent,
    # but don't hard-fail (bootstrap itself does not require the contract).
    warnings: list[str] = []
    bootstrap_cli._guard_board_isolation(
        _cfg({"backend": "adev-native"}), str(tmp_path), "contracts/missing.yaml",
        warn=warnings.append)
    assert warnings and "BACKEND_SHARES_ADEV_BOARD" in warnings[0]


def test_main_hard_fails_on_adev_native_pipeline_board(tmp_path, monkeypatch, capsys):
    # Full wiring: main() refuses BEFORE any backend write, exit 2 with the named code.
    _write_contract(tmp_path, pipeline=True)  # at the default contract path
    rel = _write_charter(tmp_path, textwrap.dedent("""\
        ---
        status: draft
        bootstrap:
          enumerate_driver: "migration_drivers.dbt:make_enumerate_driver"
          lineage_driver: "migration_drivers.dbt:make_lineage_driver"
          backend: { backend: adev-native }
        ---
        # Migration Charter: mig
    """))
    rc = bootstrap_cli.main(["--charter", rel, "--project-root", str(tmp_path)])
    assert rc == 2
    assert "BACKEND_SHARES_ADEV_BOARD" in capsys.readouterr().err
