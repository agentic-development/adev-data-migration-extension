"""Deterministic tests for extensions/data-migration/adev-extension.yaml.

Covers:
  - schema validity (kebab-case name, semver version, satisfiable requires.adev)
    via BOTH a Python-side replica of the rules AND the authoritative adev Node
    validator (parseExtensionManifest), shelled out via subprocess.
  - provides.skills + provides.domain-profile wiring.
  - provides.governance read-only / argv-only contract.
  - engine-absence: no provides.* value smuggles the engine or helper scripts.
  - provides.samples presence (the golden sample file exists on disk).

The engine (engine/) and the skills' helper scripts ride bin/install-engine.sh
out-of-band; this suite asserts they are NOT delivered through provides.*.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

# ── Paths ──────────────────────────────────────────────────────────────────
EXT_ROOT = Path(__file__).resolve().parents[1]  # extensions/data-migration/
MANIFEST_PATH = EXT_ROOT / "adev-extension.yaml"

# kebab-case + semver replicas of adev's manifest-schema.mjs patterns.
NAME_PATTERN = re.compile(r"^[a-z][a-z0-9-]*$")
SEMVER_PATTERN = re.compile(
    r"^\d+\.\d+\.\d+(?:-[a-zA-Z0-9]+(?:\.[a-zA-Z0-9]+)*)?"
    r"(?:\+[a-zA-Z0-9]+(?:\.[a-zA-Z0-9]+)*)?$"
)


# ── Fixtures / helpers ─────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def manifest() -> dict:
    assert MANIFEST_PATH.exists(), f"manifest not found at {MANIFEST_PATH}"
    return yaml.safe_load(MANIFEST_PATH.read_text())


def _resolve_adev_root() -> Path | None:
    """Resolve the installed adev plugin root.

    Mirrors the `adev` shell function: pick the highest semver dir under the
    plugin cache. Honors an explicit ADEV_ROOT override when set.
    """
    override = os.environ.get("ADEV_ROOT")
    if override and Path(override, "lib", "extensions", "manifest-schema.mjs").exists():
        return Path(override)
    cache = Path.home() / ".claude/plugins/cache/agentic-development/adev"
    if not cache.is_dir():
        return None
    versions = [
        d for d in cache.iterdir()
        if d.is_dir() and re.match(r"^\d+\.\d+\.\d+$", d.name)
    ]
    if not versions:
        return None
    versions.sort(key=lambda d: [int(x) for x in d.name.split(".")])
    return versions[-1]


def _iter_provides_strings(provides: object):
    """Yield every string scalar reachable inside provides.* (deep walk)."""
    if isinstance(provides, str):
        yield provides
    elif isinstance(provides, dict):
        for v in provides.values():
            yield from _iter_provides_strings(v)
    elif isinstance(provides, list):
        for v in provides:
            yield from _iter_provides_strings(v)


# ── Tests ──────────────────────────────────────────────────────────────────
def test_manifest_schema_valid(manifest):
    """name kebab-case, version semver, requires.adev a satisfiable range;
    AND the authoritative adev Node validator agrees (parseExtensionManifest)."""
    assert NAME_PATTERN.match(str(manifest["name"])), manifest["name"]
    assert len(str(manifest["name"])) <= 64
    assert SEMVER_PATTERN.match(str(manifest["version"])), manifest["version"]
    assert len(str(manifest["version"])) <= 32

    requires = manifest.get("requires", {})
    adev_range = requires.get("adev")
    assert adev_range, "requires.adev must be present"
    # Satisfiable range: a comparator against a concrete version.
    assert re.search(r"\d+\.\d+\.\d+", str(adev_range)), adev_range

    # Authoritative check via the adev Node validator.
    adev_root = _resolve_adev_root()
    if adev_root is None:
        pytest.skip("adev plugin root not resolvable; skipping Node validator check")
    schema_mod = adev_root / "lib/extensions/manifest-schema.mjs"
    script = (
        "import {readFileSync} from 'fs';"
        f"import {{parseExtensionManifest}} from {json.dumps(str(schema_mod))};"
        f"const r=parseExtensionManifest(readFileSync({json.dumps(str(MANIFEST_PATH))},'utf8'));"
        "process.stdout.write(JSON.stringify({valid:r.valid,code:r.code,message:r.message}));"
    )
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["valid"] is True, result


def test_skills_and_domain_wired(manifest):
    """Both skills present with on-disk source_dirs; domain extends data-engineering."""
    provides = manifest["provides"]
    skills = provides["skills"]
    names = {s["name"] for s in skills}
    assert {"migrate-bootstrap", "migrate-orchestrate"} <= names, names
    for s in skills:
        src = EXT_ROOT / s["source_dir"] / "SKILL.md"
        assert src.exists(), f"skill source missing: {src}"
        assert s.get("description"), f"skill {s['name']} missing description"

    dp = provides["domain-profile"]
    assert dp["extends"] == "data-engineering", dp
    assert (EXT_ROOT / dp["path"]).is_dir(), dp["path"]


def test_governance_read_only(manifest):
    """Every governance entry has an explicit id; no quality-gate command is a
    shell string (must be argv list); no entry references a network operation."""
    governance = manifest["provides"]["governance"]
    assert governance, "provides.governance must be non-empty"
    network_tokens = ("http://", "https://", "curl", "wget", "ssh", "nc ", "ftp")
    for block in governance:
        assert block["target"] in {"review.yaml", "validate.yaml", "gates.yaml"}, block
        for entry in block["entries"]:
            assert entry.get("id"), f"governance entry missing id: {entry}"
            if "command" in entry:
                assert isinstance(entry["command"], list), (
                    f"{entry['id']}: command must be an argv list, not a shell string"
                )
                assert all(isinstance(a, str) for a in entry["command"])
            if "profile" in entry:
                assert entry["profile"] == "read-only", (
                    f"{entry['id']}: profile must be read-only"
                )
            # No network references anywhere in the entry's flat values.
            blob = json.dumps(entry).lower()
            for tok in network_tokens:
                assert tok not in blob, f"{entry['id']}: network token '{tok}' present"


def test_engine_absent_from_provides(manifest):
    """No provides.* value references the engine or the install-engine bootstrap."""
    provides = manifest["provides"]
    forbidden = ("engine/", "engine\\", "/engine", "backends/", "install-engine",
                 "bootstrap.py", "orchestrate.py")
    for value in _iter_provides_strings(provides):
        low = value.lower()
        for needle in forbidden:
            assert needle not in low, (
                f"engine/helper leaked into provides.*: '{value}' contains '{needle}'"
            )
    # Defensive: the bare word 'engine' must not appear as a standalone path seg.
    for value in _iter_provides_strings(provides):
        segs = re.split(r"[\\/]", value)
        assert "engine" not in segs, f"'engine' path segment in provides.*: {value}"


def test_sample_present(manifest):
    """provides.samples lists >=1 entry and the referenced file exists on disk."""
    samples = manifest["provides"].get("samples")
    assert samples, "provides.samples must list at least one sample"
    for s in samples:
        rel = s if isinstance(s, str) else s.get("src")
        assert rel, f"sample entry has no path: {s}"
        assert (EXT_ROOT / rel).exists(), f"sample file missing: {rel}"
