"""Unit tests for ``next_action`` — the per-entity next-phase + driver resolver.

Covers successor computation, driver resolution (and the unresolved hard-stop),
charset-validated positional token substitution (SEC-DR-1), ``macro_next`` for
pipeline drivers, and the CLI tagged-union emission with the 0/2/3 exit-code map.
All reads are fresh from disk (no persisted state); the resolver is read-only.
"""

import next_action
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
