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
