"""The profile ships exactly the seven adev-recognized domain-config files.

Per the spec: the profile must contain exactly the seven recognized files and nothing relying on
a non-recognized filename being shippable; ``domain.yaml`` must NOT be present (the installer
generates it). An extra non-recognized file is a non-fatal warning shape (catch accidental
inclusions / stray secrets) — surfaced here as an explicit assertion so review sees it.
"""

from pathlib import Path


def _profile_files(profile_dir: Path) -> set:
    """Top-level files in the profile dir (excludes the tests/ package and dotfiles)."""
    return {
        p.name
        for p in profile_dir.iterdir()
        if p.is_file() and not p.name.startswith(".")
    }


def test_profile_contains_exactly_the_seven_recognized_files(profile_dir, recognized_files):
    present = _profile_files(profile_dir)
    missing = recognized_files - present
    assert not missing, f"profile missing recognized files: {sorted(missing)}"
    extra = present - recognized_files
    assert not extra, (
        f"profile contains non-recognized file(s) {sorted(extra)} — these will NOT be installed "
        "(installer copies only recognized filenames); remove or relocate them"
    )


def test_domain_yaml_is_not_hand_authored(profile_dir):
    assert not (profile_dir / "domain.yaml").exists(), (
        "domain.yaml must NOT be authored in the profile — the installer generates it with "
        "`extends: data-engineering`"
    )


def test_validate_yaml_not_shipped(profile_dir):
    # validate.yaml is a recognized filename but this profile intentionally does not ship it;
    # guard against it being added without a corresponding shape test.
    assert not (profile_dir / "validate.yaml").exists(), (
        "validate.yaml is not part of this profile's shipped set"
    )
