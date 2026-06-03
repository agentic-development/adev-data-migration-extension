"""Fixture-target round-trip (charter non-negotiable, inherited by all specs).

Emulates ``adev extension install`` for this profile against a scratch project: copies the seven
recognized files into ``.context-index/domains/data-migration/`` and generates ``domain.yaml``
(``extends: data-engineering``) exactly as ``installDomainProfile`` does, then runs the real
``adev domain resolve`` CLI (subprocess, ``shell=False``) for a fixture entity and asserts the
domain resolves to ``data-migration`` extending ``data-engineering``. Finally asserts the charter
and spec templates render (placeholder substitution) for a fixture entity drawn from
``fixtures/adev-migrations-eval``.

``adev`` is a shell function (not a PATH binary), so we resolve the underlying Node CLI entry
point under ``~/.claude/plugins/cache/agentic-development/adev/<version>/cli/index.mjs`` and invoke
it via ``node`` directly. The test skips gracefully (recording why) if Node or the adev CLI is not
available, so it never produces a false failure in a CLI-less environment.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
PROFILE_DIR = REPO_ROOT / "extensions/data-migration/domain"
FIXTURE_DIR = REPO_ROOT / "fixtures/adev-migrations-eval"

RECOGNIZED_FILES = [
    "charter-template.md",
    "spec-template.md",
    "reviewers.yaml",
    "gates.yaml",
    "verification.yaml",
    "gate-config.yaml",
    "test-config.yaml",
]

# A real entity in the eval fixture (dbt mart model) — used as the migration entity slug.
FIXTURE_ENTITY = "order_summary"


def _resolve_adev_cli() -> Path | None:
    """Locate the latest adev CLI entry point (index.mjs) under the plugin cache, or None."""
    cache = Path.home() / ".claude/plugins/cache/agentic-development/adev"
    if not cache.is_dir():
        return None
    versions = sorted(
        (p for p in cache.iterdir() if p.is_dir() and re.fullmatch(r"\d+\.\d+\.\d+", p.name)),
        key=lambda p: [int(x) for x in p.name.split(".")],
    )
    for ver in reversed(versions):
        cli = ver / "cli/index.mjs"
        if cli.is_file():
            return cli
    return None


def _install_profile(project_root: Path, name: str = "data-migration", parent: str = "data-engineering") -> Path:
    """Emulate installDomainProfile: copy recognized files + generate domain.yaml with extends."""
    domain_dir = project_root / ".context-index" / "domains" / name
    domain_dir.mkdir(parents=True, exist_ok=True)
    for fname in RECOGNIZED_FILES:
        shutil.copyfile(PROFILE_DIR / fname, domain_dir / fname)
    (domain_dir / "domain.yaml").write_text(f"extends: {parent}\n", encoding="utf-8")
    return domain_dir


def _write_minimal_context_index(project_root: Path) -> None:
    """Write a minimal manifest.yaml selecting the data-migration project domain."""
    ctx = project_root / ".context-index"
    ctx.mkdir(parents=True, exist_ok=True)
    (ctx / "manifest.yaml").write_text(
        "project:\n  name: scratch-eval\n  domain: data-migration\nmodules: []\n",
        encoding="utf-8",
    )


def test_fixture_target_domain_resolves(tmp_path):
    cli = _resolve_adev_cli()
    if cli is None:
        pytest.skip("adev CLI (cli/index.mjs) not found under the plugin cache — skipping round-trip")
    if shutil.which("node") is None:
        pytest.skip("node not on PATH — adev CLI cannot run; skipping round-trip")

    # 1. Build a scratch consumer project and install the profile the way the installer would.
    _write_minimal_context_index(tmp_path)
    domain_dir = _install_profile(tmp_path)

    # 2. The installer-generated domain.yaml carries the extends chain.
    assert (domain_dir / "domain.yaml").read_text(encoding="utf-8").strip() == "extends: data-engineering"
    for fname in RECOGNIZED_FILES:
        assert (domain_dir / fname).is_file(), f"installer did not place {fname}"
    assert not (domain_dir / "validate.yaml").exists()

    # 3. Run the real `adev domain resolve` for a fixture entity (shell=False), cwd = scratch root.
    proc = subprocess.run(
        ["node", str(cli), "domain", "resolve", "--module", FIXTURE_ENTITY],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        shell=False,
        timeout=60,
    )
    assert proc.returncode == 0, f"adev domain resolve failed: {proc.stderr or proc.stdout}"
    payload = json.loads(proc.stdout)
    assert payload["domain"]["resolved_domain"] == "data-migration", payload
    assert payload["domain"]["source_level"] == "project", payload


def test_templates_render_for_fixture_entity(tmp_path):
    """The charter + spec templates substitute placeholders for a fixture entity (render check)."""
    assert FIXTURE_DIR.is_dir(), "eval fixture missing"
    # Fixture entity exists as a real dbt model in the eval fixture.
    assert (FIXTURE_DIR / "dbt_project/models/marts/order_summary.sql").is_file()

    substitutions = {
        "module_name": "order_pipeline",
        "date": "2026-06-03",
        "entity_type": "transformation_pipeline",
        "phase": "BUILD",
        "source_system": "legacy_warehouse",
        "target_framework": "target_runtime",
        "task_backend": "json",
        "eval_fixture": "adev-migrations-eval",
        "fixture_entity": FIXTURE_ENTITY,
        "fixture_entity_slug": FIXTURE_ENTITY,
    }

    def _render(text: str) -> str:
        def repl(m):
            return substitutions.get(m.group(1).strip(), m.group(0))

        return re.sub(r"\{\{\s*([a-z_]+)\s*\}\}", repl, text)

    charter_rendered = _render((PROFILE_DIR / "charter-template.md").read_text(encoding="utf-8"))
    spec_rendered = _render((PROFILE_DIR / "spec-template.md").read_text(encoding="utf-8"))

    # The charter renders the eval-fixture pointer; the spec renders the fixture entity slot.
    assert "fixtures/adev-migrations-eval/" in charter_rendered, "charter-template: eval fixture did not render"
    assert FIXTURE_ENTITY in spec_rendered, "spec-template: fixture entity did not render"

    # No leftover placeholder for a key we provided a value for, in either template.
    for tmpl_name, rendered, keys in [
        ("charter-template.md", charter_rendered, ("module_name", "entity_type", "eval_fixture")),
        ("spec-template.md", spec_rendered, ("module_name", "entity_type", "phase", "fixture_entity")),
    ]:
        for key in keys:
            assert "{{ " + key + " }}" not in rendered, f"{tmpl_name}: placeholder {{{{ {key} }}}} not substituted"
