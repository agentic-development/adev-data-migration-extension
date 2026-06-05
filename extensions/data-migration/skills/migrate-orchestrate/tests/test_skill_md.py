"""Task 6: structural lint for migrate-orchestrate/SKILL.md.

Parses the authored SKILL.md and asserts the required sections exist (no prose
behavior is executed here — that is the helper's job, covered by the other
suites). The required shape mirrors the migrate-bootstrap sibling plus the
orchestrate-specific delegation contract and error table.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_SKILL_MD = Path(__file__).resolve().parents[1] / "SKILL.md"


@pytest.fixture(scope="module")
def text() -> str:
    assert _SKILL_MD.exists(), f"SKILL.md missing at {_SKILL_MD}"
    return _SKILL_MD.read_text(encoding="utf-8")


def _frontmatter(text: str) -> str:
    # YAML frontmatter is the first ---...--- block.
    assert text.startswith("---"), "SKILL.md must open with YAML frontmatter"
    end = text.index("---", 3)
    return text[3:end]


def test_frontmatter_name_and_description(text):
    fm = _frontmatter(text)
    assert "name: migrate-orchestrate" in fm
    # A non-empty description line.
    desc_lines = [
        ln for ln in fm.splitlines() if ln.strip().startswith("description:")
    ]
    assert desc_lines, "frontmatter must carry a description"
    assert len(desc_lines[0].split("description:", 1)[1].strip()) > 0


def test_announce_at_start_line(text):
    assert "Announce at start" in text


def test_invocation_modes_block(text):
    for flag in ("--charter", "--entity", "--resume", "--until", "--max-parallel", "--dry-run"):
        assert flag in text, f"invocation modes must list {flag}"


def test_idempotency_and_dry_run_sections(text):
    assert "## Idempotency" in text
    assert "## --dry-run" in text or "## Dry-run" in text or "## Dry Run" in text


def test_delegation_only_contract_present(text):
    lowered = text.lower()
    assert "delegation-only" in lowered or "delegation only" in lowered
    # Coordinator-only: never does a phase's work itself.
    assert "never" in lowered and "phase" in lowered


def test_error_table_names_codes(text):
    for code in ("DRIVER_NOT_FOUND", "STAMP_MISSING", "PATH_ESCAPE"):
        assert code in text, f"error table must name {code}"


def test_hard_stop_exit_3_reconciliation_noted(text):
    # The engine's authoritative unresolved-driver hard-stop is exit 3.
    assert "exit 3" in text or "EXIT_UNRESOLVED" in text


def test_references_the_helper(text):
    assert "orchestrate.py" in text


def test_macro_pipeline_chain_documented(text):
    # The fixed adev sub-pipeline must be named for the pipeline driver kind.
    for step in ("specify", "implement", "validate"):
        assert step in text
