"""Shared fixtures for the domain-profile test suite.

Exposes the profile directory path, the recognized-filenames set, and a scratch-fixture copier
that emulates what ``adev extension install`` does (copy the seven recognized files into a
consumer's ``.context-index/domains/<name>/`` and generate ``domain.yaml`` with ``extends``).
Mirrors the REPO_ROOT-resolution + scratch-copy pattern used by the engine's fixture-target tests.
"""

import shutil
from pathlib import Path

import pytest

# extensions/data-migration/domain/tests/ -> repo root is parents[4].
REPO_ROOT = Path(__file__).resolve().parents[4]
PROFILE_DIR = REPO_ROOT / "extensions/data-migration/domain"

# The seven adev-recognized domain-config filenames (mirrors lib/domains/constants.mjs's
# DOMAIN_CONFIG_FILENAMES, minus validate.yaml which this profile does not ship). domain.yaml is
# NOT in this set — the installer generates it; the profile must never hand-author it.
RECOGNIZED_FILES = frozenset(
    {
        "charter-template.md",
        "spec-template.md",
        "reviewers.yaml",
        "gates.yaml",
        "verification.yaml",
        "gate-config.yaml",
        "test-config.yaml",
    }
)


@pytest.fixture
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture
def profile_dir() -> Path:
    return PROFILE_DIR


@pytest.fixture
def recognized_files() -> frozenset:
    return RECOGNIZED_FILES


@pytest.fixture
def install_profile():
    """Return an installer fn emulating ``installDomainProfile`` into a scratch project.

    install(project_root, name="data-migration", parent="data-engineering") copies every
    recognized profile file into ``project_root/.context-index/domains/<name>/`` and writes
    ``domain.yaml`` with ``extends: <parent>``. Returns the created domain dir.
    """

    def _install(project_root: Path, name: str = "data-migration", parent: str = "data-engineering") -> Path:
        domain_dir = project_root / ".context-index" / "domains" / name
        domain_dir.mkdir(parents=True, exist_ok=True)
        for fname in sorted(RECOGNIZED_FILES):
            src = PROFILE_DIR / fname
            if src.is_file():
                shutil.copyfile(src, domain_dir / fname)
        (domain_dir / "domain.yaml").write_text(f"extends: {parent}\n", encoding="utf-8")
        return domain_dir

    return _install
