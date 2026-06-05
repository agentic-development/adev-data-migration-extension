"""Severity-stamping + cross-spec-seam contract for the profile's ``reviewers.yaml``.

A consumer running ``/adev:review-specs`` under the ``data-migration`` domain must get
*stamped* reviewer severities, not the degraded all-warning fallback. Per adev's reviewer-merge
contract (lib/domains/merge-reviewers.mjs), a reviewer entry stamps iff it carries a non-empty
``id``; ``REVIEWER_DEFAULTS`` fill ``dispatch`` / ``profile`` / ``severity_cap`` / ``context_pack``
when absent. An entry missing ``id`` is *skipped* with a ``DOMAIN_CONFIG_MERGE_WARN`` — that is the
degradation this profile must never ship.

This case is seeded under Task 3 (authoring reviewers.yaml) and finalized in Task 7. It resolves
the profile dir directly so it runs standalone before the shared conftest exists.
"""

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[4]
PROFILE_DIR = REPO_ROOT / "extensions/data-migration/domain"

# Mirror of REVIEWER_DEFAULTS' severity_cap allowance + the documented stamping rule.
VALID_SEVERITY_CAPS = {"blocker", "warning", "info"}
VALID_DISPATCH = {"always", "conditional", "on-demand"}


def _load_reviewers() -> dict:
    return yaml.safe_load((PROFILE_DIR / "reviewers.yaml").read_text(encoding="utf-8"))


def test_reviewers_yaml_exists_and_parses():
    path = PROFILE_DIR / "reviewers.yaml"
    assert path.is_file(), "reviewers.yaml missing from the profile"
    data = _load_reviewers()
    assert isinstance(data, dict), "reviewers.yaml must be a mapping"
    assert isinstance(data.get("reviewers"), list) and data["reviewers"], (
        "reviewers.yaml must declare a non-empty `reviewers` list"
    )


def test_every_reviewer_would_stamp():
    """No reviewer is missing the id that makes it stamp; severity_cap is recognized."""
    data = _load_reviewers()
    for entry in data["reviewers"]:
        assert isinstance(entry, dict), "each reviewer must be a mapping"
        rid = entry.get("id")
        assert isinstance(rid, str) and rid.strip(), (
            "reviewer missing non-empty id — would be skipped (DOMAIN_CONFIG_MERGE_WARN, degraded)"
        )
        # severity_cap is either explicit-and-valid or absent (filled by REVIEWER_DEFAULTS).
        cap = entry.get("severity_cap")
        assert cap is None or cap in VALID_SEVERITY_CAPS, (
            f"reviewer {rid!r}: unrecognized severity_cap {cap!r}"
        )
        dispatch = entry.get("dispatch")
        assert dispatch is None or dispatch in VALID_DISPATCH, (
            f"reviewer {rid!r}: unrecognized dispatch {dispatch!r}"
        )


def test_cross_spec_seam_reviewer_present():
    """At least one reviewer checks cross-spec seams, emitting the two seam error codes."""
    data = _load_reviewers()
    blob = yaml.safe_dump(data)
    assert "INTERFACE_SHAPE_MISMATCH" in blob, (
        "no reviewer references INTERFACE_SHAPE_MISMATCH (cross-spec-seam reviewer missing)"
    )
    assert "ERROR_CODE_COLLISION" in blob, (
        "no reviewer references ERROR_CODE_COLLISION (cross-spec-seam reviewer missing)"
    )


# ── Task 7: no-degradation merge emulation ─────────────────────────────────


def _emulate_merge_warnings(overlay: dict) -> list:
    """Re-implement lib/domains/merge-reviewers.mjs's warning conditions for the domain overlay.

    Mirrors the JS contract: an unknown merge_strategy warns; a reviewer entry missing `id` is
    skipped with a DOMAIN_CONFIG_MERGE_WARN (the degradation this profile must never ship).
    Returns the list of warning messages a consumer would see merging this overlay with no
    governance overlay.
    """
    warnings = []
    strategy = overlay.get("merge_strategy", "append")
    if strategy not in {"append", "replace"}:
        warnings.append(f"Unknown merge_strategy '{strategy}'")
    if strategy == "replace":
        warnings.append("Domain replaced base reviewers.")
    for entry in overlay.get("reviewers", []):
        if not isinstance(entry, dict) or not entry.get("id"):
            warnings.append("Reviewer entry missing required id field — skipped.")
    return warnings


def test_merge_emits_no_degradation_warnings():
    """Merging this overlay (no governance) produces zero warnings — config is not degraded."""
    overlay = _load_reviewers()
    warnings = _emulate_merge_warnings(overlay)
    assert warnings == [], f"profile reviewers.yaml would degrade the merge: {warnings}"


def test_merge_strategy_is_recognized():
    overlay = _load_reviewers()
    assert overlay.get("merge_strategy", "append") in {"append", "replace"}, (
        "reviewers.yaml merge_strategy must be append or replace (else a merge warning is emitted)"
    )


def test_reviewers_carry_explicit_severity_cap():
    """Every reviewer pins severity_cap explicitly so stamping does not rely on defaults."""
    overlay = _load_reviewers()
    for entry in overlay["reviewers"]:
        assert entry.get("severity_cap") in VALID_SEVERITY_CAPS, (
            f"reviewer {entry.get('id')!r} should pin an explicit, valid severity_cap"
        )
