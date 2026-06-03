"""Vendor-neutrality + migration-shape checks for the profile's markdown templates.

The shipped ``data-migration`` domain profile carries a ``charter-template.md`` and a
``spec-template.md``. Both must be *migration-shaped* (entity / lineage / phase-contract /
fixture-target sections) yet *vendor-neutral*: no source-system, cloud, or target-framework
brand names baked in (constitution principle "Backend- and tooling-agnostic by contract").

These cases are seeded under their authoring tasks (Task 1 charter-template, Task 2
spec-template) and finalized in Task 7. They resolve the profile dir directly (no conftest
dependency) so they run standalone before the shared conftest exists.
"""

from pathlib import Path

# extensions/data-migration/domain/tests/ -> repo root is parents[4]
REPO_ROOT = Path(__file__).resolve().parents[4]
PROFILE_DIR = REPO_ROOT / "extensions/data-migration/domain"

# Brand names that would couple the profile to one stack. Migration templates must read
# as neutral placeholders, never these.
FORBIDDEN_VENDOR_TOKENS = ["ADF", "Databricks", "dbt", "Airflow"]


def _read(name: str) -> str:
    return (PROFILE_DIR / name).read_text(encoding="utf-8")


def _assert_no_vendor_tokens(text: str, where: str) -> None:
    lowered = text.lower()
    for token in FORBIDDEN_VENDOR_TOKENS:
        assert token.lower() not in lowered, f"{where}: forbidden vendor token {token!r} present"


# ── Task 1: charter-template.md ────────────────────────────────────────────


def test_charter_template_exists_and_nonempty():
    path = PROFILE_DIR / "charter-template.md"
    assert path.is_file(), "charter-template.md missing from the profile"
    assert path.read_text(encoding="utf-8").strip(), "charter-template.md is empty"


def test_charter_template_is_migration_shaped():
    text = _read("charter-template.md")
    # Migration-shaped section headers (vendor-neutral wording).
    for header in ["Entity Types", "Source", "Target Framework", "Data Lineage"]:
        assert header in text, f"charter-template.md missing migration section: {header!r}"
    # Pointer to the phase contract the orchestrator drives.
    assert "migration-phases.yaml" in text, (
        "charter-template.md must point at the phase contract (contracts/migration-phases.yaml)"
    )


def test_charter_template_is_vendor_neutral():
    _assert_no_vendor_tokens(_read("charter-template.md"), "charter-template.md")


# ── Task 2: spec-template.md ───────────────────────────────────────────────


def test_spec_template_exists_and_nonempty():
    path = PROFILE_DIR / "spec-template.md"
    assert path.is_file(), "spec-template.md missing from the profile"
    assert path.read_text(encoding="utf-8").strip(), "spec-template.md is empty"


def test_spec_template_is_per_entity_per_phase_shaped():
    text = _read("spec-template.md")
    for header in ["Behavioral Contract", "Entity", "Phase", "Error Cases"]:
        assert header in text, f"spec-template.md missing migration section: {header!r}"


def test_spec_template_carries_fixture_target_slot():
    text = _read("spec-template.md")
    # The slot the charter contract requires: every spec verifies against the eval fixture.
    assert "Fixture-Target" in text, "spec-template.md missing the Fixture-Target slot heading"
    assert "fixtures/" in text, (
        "spec-template.md Fixture-Target slot must reference the eval fixture under fixtures/"
    )


def test_spec_template_is_vendor_neutral():
    _assert_no_vendor_tokens(_read("spec-template.md"), "spec-template.md")
