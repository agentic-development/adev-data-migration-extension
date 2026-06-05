# Validation Report: Phase-Contract Core — loader, validator, and path-safety

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/migration-engine/phase-contract-core.spec.md
> **Plan:** .context-index/specs/features/migration-engine/phase-contract-core.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS

Gate source: `governance/gates.yaml` is absent; `governance/` directory does not exist. The
domain loader returned a stale default `npm test` gate that is inappropriate for this Python
engine. The constitution's Quality Gates section is authoritative for this repo: `pytest -q`
and `ruff check .`. Both were run, scoped to this spec's source root
(`extensions/data-migration/engine/`) plus `contracts/`.

- Tests (`pytest -q extensions/data-migration/engine/`): PASS — **111 passed, 18 skipped** (0.16s).
  The 18 skips are br/board-optional `skipif` guards (out of this spec's scope).
- Lint (`ruff check extensions/data-migration/engine/ extensions/data-migration/contracts/`): PASS — "All checks passed!"
- Typecheck: N/A — no typecheck gate configured for the Python engine.

> Scope note: pre-existing failures inside `fixtures/adev-migrations-eval/` (the eval
> submodule's own code missing a yaml dep) are outside this spec's source roots
> (manifest `source-manifest` files + plan File Structure) and are not gate failures for
> this validation.

## Check 1.5: Source Manifest Verification — PASS

`adev source-manifest verify` → `PASS — source manifest matches (sha: 67062b8)`. All 9 listed
source files are unchanged since stamping, and every file is committed to git (verified via
`git log --oneline -1 -- <file>`):
- `contracts/migration-phases.yaml` (8b46ca5)
- `engine/path_safety.py`, `phase_contract_errors.py`, `tests/test_path_safety.py` (c221582)
- `engine/tests/test_phase_contract.py` (8ec429d)
- `engine/phase_contract.py` (3a6b798)
- `engine/tests/test_reference_contract.py` + contract (8b46ca5)

## Check 1.6: Code-Side Drift — PASS

`adev verify spec --check-drift` → `{"drifted": false, ...}`. No `drift_detected` flag set.
Source-manifest fallback (Check 1.5) also clean.

## Check 2: Spec Compliance — PASS

Every acceptance criterion verified against the actual source (Read-tool grounded):

- **`migration-phases@1` schema documented (every field + allowed values):** PASS —
  `phase_contract.py:10-44` module docstring documents the full format with allowed value
  sets (`DRIVER_KINDS`, `PROBE_KINDS`, `PROBE_REACHED_WHEN` at lines 70-72) plus the spec's
  normative section.
- **Loader returns normalized object (entity types → ordered phases with `index`, probe,
  driver; + `dependencies`); no writes:** PASS — `_normalize` (`phase_contract.py:114-149`)
  assigns zero-based `index` from list position; `load_contract` (152-186) reads only. Verified
  by `test_load_normalizes_phase_index` (indices `[0,1]`).
- **`SKILL_BY_PHASE` map `{(entity_type, phase): {name, kind, command}}`:** PASS —
  `skill_by_phase` (295-311) returns the full driver object. Verified by
  `test_skill_by_phase_projection` (exact `toEqual`-style dict assertion).
- **Safe YAML loader (no alias/anchor, no custom constructors) behind a file-size guard
  (`CONTRACT_TOO_LARGE`):** PASS — `_NoAliasSafeLoader` (75-96) overrides `compose_node` to
  reject aliases; size stat-guard at 177-178 fires before reading the body. Verified by
  `test_alias_anchor_rejected` and `test_oversize_contract_fails_before_materialization`.
- **Bounded echo (≤128 chars, printable-only); `command` never echoed:** PASS — `bound_echo`
  (`phase_contract_errors.py:55-69`) strips non-printables and caps at 128; `summary`
  (314-336) never includes `command`. Verified by `test_error_value_is_bounded_and_printable`
  and `test_summary_never_echoes_command`.
- **Each error case emits its exact named code on stderr + exit 2, writing nothing:** PASS —
  every code raised via `ContractError(code, ...)` with `exit_code=2`. The 16-case parametrized
  `test_invalid_cases_named_code` asserts exact `code` AND `exit_code == 2` for every Error
  Cases row (UNSUPPORTED_SCHEMA_VERSION, NO_ENTITY_TYPES, EMPTY_PHASE_LIST,
  DUPLICATE_PHASE_NAME, INVALID_PHASE_NAME, MISSING_DRIVER, INVALID_DRIVER_KIND, INVALID_PROBE
  ×2, MISSING_COMMAND ×3, INVALID_ENTITY_TYPE_NAME, UNKNOWN_GATE_PHASE).
- **Path-safety guard rejects `..`, absolute escapes, symlink escapes with `PATH_ESCAPE:<path>`
  before any read:** PASS — `safe_resolve` (`path_safety.py:44-84`) lexically rejects `..`,
  realpath-resolves, asserts `commonpath` containment; `safe_open` (87-107) uses `O_NOFOLLOW`.
  Verified by `test_rejects_dotdot_component`, `test_rejects_absolute_outside_root`,
  `test_rejects_symlink_escape`, plus `test_path_escape_rejected_before_read`.
- **`validate` JSON summary `{schema, entity_types:[{name,phase_count}], driver_kinds, ok:true}`:**
  PASS — `summary` (314-336) emits exactly this shape. Verified by `test_validate_summary_shape`.
- **Fixture-target (charter non-negotiable): reference `migration-phases.yaml` loads + validates
  clean with expected bindings:** PASS — `contracts/migration-phases.yaml` defines
  `ingestion_pipeline` (ENUMERATE/LOAD/VERIFY) and `transformation_pipeline`
  (MODEL/GENERATE/BUILD/TEST) with vendor-neutral driver kinds and a `VERIFY` gate phase.
  Verified by `test_reference_contract_validates_clean`,
  `test_reference_contract_expected_bindings`, and
  `test_reference_contract_entity_type_names_are_vendor_neutral`.
- **Unit tests cover valid + each invalid + every path-safety case + fixture-target:** PASS —
  all three test modules present and passing.

**Test integrity:** Assertions are strict (exact `code` + `exit_code` matches, `toEqual`-style
dict equality on `SKILL_BY_PHASE`, exact index lists). No loose matchers, conditional skips, or
always-true assertions on load-bearing checks. One benign tautology in
`test_summary_never_echoes_command` (`... or True` on an entity-name guard) is harmless — the
load-bearing assertions in that test (`"{slug}" not in repr(s)`, `"enum" not in repr(...)`)
remain strict. No specification-gaming detected.

## Check 4: Constitution Compliance — PASS

- **Architecture boundaries:** PASS — the PyYAML dependency crosses the "adding a dependency"
  boundary; it was **explicitly approved by the operator** (declared in
  `engine/pyproject.toml:1-17`, used only via the safe `_NoAliasSafeLoader`, never `yaml.load`
  with the default loader). No schema/manifest/backend-interface change. Not a violation.
- **Non-negotiable principles:** PASS —
  - P1 (Delegation-only / one driver per `(entity_type,phase)`): loader enforces a required
    `driver` per phase and rejects `UNRESOLVED` as a contract kind
    (`test_unresolved_is_not_a_legal_driver_kind`).
  - P3 (Backend/tooling-agnostic): no vendor concept in any field/entity/phase name;
    `test_reference_contract_entity_type_names_are_vendor_neutral` enforces it.
  - P4 (Credentials by name only): `command` argv is never echoed in errors or summaries;
    `bound_echo` strips non-printables.
  - P6 (Fail visibly): every failure is a distinct named code + exit 2; no silent truncation.
- **Coding standards:** PASS — snake_case Python, stdlib-first (one operator-approved dep),
  fail-fast with named error code + offending field, path-safety guard rejects `..`/absolute/
  symlink escapes. Ruff clean.

## Check 8: Boundary Compliance — N/A

No `governance/` directory configured. SKIP per skill rule ("No governance directory configured").

## Check 9: Transition Gates — N/A

No `governance/gates.yaml` defines transitions (governance directory absent). SKIP.

## Check 11: Visual Verification — N/A

No UI files in the implementation diff (CLI/library capability; spec's Visual Expectations
section: "Not applicable"). SKIP.

---

**Summary:** 6 passed (1, 1.5, 1.6, 2, 4), 3 skipped (8, 9, 11 — not applicable / unconfigured),
0 failed. The implementation satisfies every acceptance criterion, stays within charter scope,
respects the constitution, and passes all quality gates.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, and 13 have
> been relocated by `check-set-restructure.spec.md` (see `/adev:review-specs`,
> `/adev:hygiene` Audit Pass 20, `/adev:reconcile`, and the post-validate heuristic-extraction
> hook). The gaps in numbering are intentional.
