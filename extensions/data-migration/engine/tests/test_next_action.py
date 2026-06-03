"""Unit tests for ``next_action`` — the per-entity next-phase + driver resolver.

Covers successor computation, driver resolution (and the unresolved hard-stop),
charset-validated positional token substitution (SEC-DR-1), ``macro_next`` for
pipeline drivers, and the CLI tagged-union emission with the 0/2/3 exit-code map.
All reads are fresh from disk (no persisted state); the resolver is read-only.
"""

import next_action
from lifecycle_log import append_transition
from phase_contract import load_contract

# A contract whose transformation_pipeline enum is [MODEL, GENERATE, BUILD, TEST]
# with vendor-neutral driver kinds — mirrors the reference fixture shape.
_CONTRACT_YAML = """\
schema: migration-phases@1

entity_types:
  transformation_pipeline:
    phases:
      - name: MODEL
        driver:
          name: model_shape
          kind: skill
          command: ["migrate", "model", "{entity}", "{slug}"]
      - name: GENERATE
        driver:
          name: generate_target
          kind: skill
          command: ["migrate", "generate", "{entity}", "{slug}"]
      - name: BUILD
        driver:
          name: build_target
          kind: cli
          command: ["migrate", "build", "{entity}"]
      - name: TEST
        driver:
          name: test_target
          kind: cli
          command: ["migrate", "test", "{entity}"]
"""


def _write_contract(tmp_path, body=_CONTRACT_YAML):
    p = tmp_path / "migration-phases.yaml"
    p.write_text(body, encoding="utf-8")
    return load_contract(tmp_path, p)


# ---------------------------------------------------------------------------
# Task 1 — successor phase computation
# ---------------------------------------------------------------------------


def test_next_phase_p_unknown_returns_first(tmp_path):
    contract = _write_contract(tmp_path)
    assert (
        next_action.next_phase(contract, "transformation_pipeline", next_action.P_UNKNOWN)
        == "MODEL"
    )


def test_next_phase_advances_one(tmp_path):
    contract = _write_contract(tmp_path)
    assert next_action.next_phase(contract, "transformation_pipeline", "MODEL") == "GENERATE"


def test_next_phase_terminal_returns_none(tmp_path):
    contract = _write_contract(tmp_path)
    assert next_action.next_phase(contract, "transformation_pipeline", "TEST") is None


def test_next_phase_unknown_entity_type_raises(tmp_path):
    from lifecycle_errors import LifecycleError

    contract = _write_contract(tmp_path)
    try:
        next_action.next_phase(contract, "no_such_type", "MODEL")
    except LifecycleError as exc:
        assert exc.code == "UNKNOWN_ENTITY_TYPE"
        assert exc.exit_code == 2
    else:  # pragma: no cover
        raise AssertionError("expected LifecycleError(UNKNOWN_ENTITY_TYPE)")


# ---------------------------------------------------------------------------
# Task 2 — driver resolution + unresolved (None) path
# ---------------------------------------------------------------------------


def test_resolve_driver_returns_bound_object(tmp_path):
    contract = _write_contract(tmp_path)
    driver = next_action.resolve_driver(contract, "transformation_pipeline", "GENERATE")
    assert driver == {
        "name": "generate_target",
        "kind": "skill",
        "command": ["migrate", "generate", "{entity}", "{slug}"],
    }


def test_resolve_driver_unbound_returns_none(tmp_path):
    # A phase name that is not present in this type's SKILL_BY_PHASE projection.
    contract = _write_contract(tmp_path)
    assert next_action.resolve_driver(contract, "transformation_pipeline", "NOPE") is None


def test_resolve_driver_unbound_entity_type_returns_none(tmp_path):
    contract = _write_contract(tmp_path)
    assert next_action.resolve_driver(contract, "no_such_type", "MODEL") is None


# ---------------------------------------------------------------------------
# Task 3 — charset/length-validated positional token substitution (SEC-DR-1)
# ---------------------------------------------------------------------------


def test_validate_entity_parts_accepts_valid():
    # No raise == valid.
    next_action.validate_entity_parts("transformation_pipeline", "order_summary")
    next_action.validate_entity_parts("ingestion_pipeline", "orders-2024_v1")


def test_validate_entity_parts_rejects_slug_metacharacter():
    from lifecycle_errors import LifecycleError

    for bad in ("order/summary", "order;rm", "order summary", "$(whoami)", "a`b`"):
        try:
            next_action.validate_entity_parts("transformation_pipeline", bad)
        except LifecycleError as exc:
            assert exc.code == "INVALID_ENTITY_ID"
            assert exc.exit_code == 2
        else:  # pragma: no cover
            raise AssertionError(f"expected INVALID_ENTITY_ID for slug {bad!r}")


def test_validate_entity_parts_rejects_oversized_slug():
    from lifecycle_errors import LifecycleError

    oversized = "a" * 129
    try:
        next_action.validate_entity_parts("transformation_pipeline", oversized)
    except LifecycleError as exc:
        assert exc.code == "INVALID_ENTITY_ID"
        # Echo is bounded — never echoes the full oversized id.
        assert len(str(exc)) < 200
    else:  # pragma: no cover
        raise AssertionError("expected INVALID_ENTITY_ID for oversized slug")


def test_validate_entity_parts_rejects_bad_entity_type():
    from lifecycle_errors import LifecycleError

    try:
        next_action.validate_entity_parts("Bad-Type", "order_summary")
    except LifecycleError as exc:
        assert exc.code == "UNKNOWN_ENTITY_TYPE"  # canonical shared code
    else:  # pragma: no cover
        raise AssertionError("expected UNKNOWN_ENTITY_TYPE for malformed entity_type")


def test_substitute_command_resolves_all_tokens():
    out = next_action.substitute_command(
        ["migrate", "model", "{entity}", "{slug}", "--type={entity_type}"],
        entity="transformation_pipeline:order_summary",
        slug="order_summary",
        entity_type="transformation_pipeline",
    )
    assert out == [
        "migrate",
        "model",
        "transformation_pipeline:order_summary",
        "order_summary",
        "--type=transformation_pipeline",
    ]
    # No placeholder remains anywhere, and the result is a list (never string-joined).
    assert isinstance(out, list)
    assert all("{" not in tok and "}" not in tok for tok in out)


# ---------------------------------------------------------------------------
# Task 4 — macro_next for pipeline drivers
# ---------------------------------------------------------------------------

_ENTITY = "transformation_pipeline:order_summary"
_SLUG = "order_summary"


def _macro_log_dir(tmp_path):
    d = tmp_path / "lifecycle-state"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _stamp_macro(tmp_path, log_dir, next_phase, step):
    """Record a macro sub-event whose marker is ``<next_phase>/<step>``."""
    log = log_dir / f"{_SLUG}.jsonl"
    append_transition(
        tmp_path, log, entity=_ENTITY,
        from_=f"{next_phase}/_", to=f"{next_phase}/{step}",
    )


def test_macro_chain_is_the_fixed_adev_chain():
    assert next_action.MACRO_CHAIN == [
        "specify", "review-specs", "plan", "route", "implement", "validate",
    ]


def test_macro_next_none_recorded_returns_first(tmp_path):
    d = _macro_log_dir(tmp_path)
    assert next_action.compute_macro_next(tmp_path, d, _ENTITY, "GENERATE") == "specify"


def test_macro_next_first_undone_step(tmp_path):
    d = _macro_log_dir(tmp_path)
    _stamp_macro(tmp_path, d, "GENERATE", "specify")
    _stamp_macro(tmp_path, d, "GENERATE", "review-specs")
    assert next_action.compute_macro_next(tmp_path, d, _ENTITY, "GENERATE") == "plan"


def test_macro_next_all_done_returns_none(tmp_path):
    d = _macro_log_dir(tmp_path)
    for step in next_action.MACRO_CHAIN:
        _stamp_macro(tmp_path, d, "GENERATE", step)
    assert next_action.compute_macro_next(tmp_path, d, _ENTITY, "GENERATE") is None


def test_macro_next_is_phase_scoped(tmp_path):
    # Sub-events recorded under a DIFFERENT next_phase do not advance this one.
    d = _macro_log_dir(tmp_path)
    _stamp_macro(tmp_path, d, "BUILD", "specify")
    assert next_action.compute_macro_next(tmp_path, d, _ENTITY, "GENERATE") == "specify"
