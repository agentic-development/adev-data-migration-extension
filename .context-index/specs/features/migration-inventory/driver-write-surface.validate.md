# Validation Report: Controlled driver write surface (set-metadata / add-dep / remove-dep)

> **Date:** 2026-06-23
> **Spec:** .context-index/specs/features/migration-inventory/driver-write-surface.spec.md
> **Plan:** .context-index/specs/features/migration-inventory/driver-write-surface.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS
- Check 1a (fast): `.venv/bin/python -m pytest -q` — PASS (577 passed, 28 skipped, 7.78s)
  - The 28 skips include the rustworkx-only graph-algorithm path tests (rustworkx not installed) — expected and intentional.
- Check 1a (fast): `ruff check extensions/data-migration` — PASS ("All checks passed!")
- Check 1b (integration): no gates configured — skipped.
- Check 1c (e2e): no gates configured — skipped.

## Check 1.5: Source Manifest Verification — PASS
- `adev source-manifest verify` → PASS — source manifest matches (sha: fb50162). All 9 listed files present and unchanged since stamping.
- Git-tracked check: all 9 source/test files committed (commits 019e2b2, a2e6074, 1db4b8c, 2932d6b, 3a5b702, 2909450, 44eb0c5, 0842683).

## Check 1.6: Code-Side Drift Warning — PASS
- `adev verify spec --check-drift` → `{"drifted": false}`. No drift detected.

## Check 2: Spec Compliance — PASS
All 9 acceptance criteria verified against actual source reads:

- **set-metadata sets metadata[key] + atomic re-flush** — PASS. `write_cli.py:156-181` (`_set_metadata`) reads records, sets `target.metadata[key]`, persists via `store.write()` → `jsonl_io.write_jsonl` (temp+`os.replace`). Tested `test_inventory_write_cli.py:69-76`.
- **value stored as JSON literal when valid, else string** — PASS. `write_cli.py:117-141` (`_parse_value`) `json.loads` with string fallback; `value_type` set at `:168`. Tested `test_inventory_write_bounds.py:44-59` (int 42, string team-x, object `{"a":1}`).
- **add-dep adds edge; re-add is no-op exit 0** — PASS. `write_cli.py:184-204`; idempotency guard at `:189,197-198`. Tested `test_inventory_write_cli.py:82-93`.
- **remove-dep removes edge; remove-missing no-op exit 0** — PASS. `write_cli.py:207-226`; guard at `:215,220-221`. Tested `test_inventory_write_cli.py:96-106`.
- **add-dep cycle → DEPENDENCY_CYCLE, nothing written** — PASS. `write_cli.py:229-247` (`_guard_no_cycle`) builds candidate edge set + runs `dependency_graph.detect_cycle` BEFORE write (called at `:199`, prior to `store.write` at `:203`). Tested `test_inventory_write_cycle.py` (self-cycle, two-node cycle, non-cycle), asserting nothing written.
- **missing entity → ENTITY_NOT_FOUND, nothing written** — PASS. `write_cli.py:78-87` (`_require_entity`); probed on set-metadata target and both add-dep/remove-dep endpoints. Tested `test_inventory_write_atomicity.py:32-53`.
- **--dry-run reports and writes nothing** — PASS. `write_cli.py:177-178,200-201,222-223`. Tested `test_inventory_write_cli.py:109-118`.
- **crash mid-write leaves prior JSONL intact (atomicity)** — PASS. Inherited from `store.write` → `jsonl_io.write_jsonl` (same-dir temp + `os.replace`, temp cleaned on failure). Tested `test_inventory_write_atomicity.py:59-73` (monkeypatched `os.replace` raises; before == after bytes).
- **fixture-target acceptance; quality gates pass** — PASS. `test_inventory_write_fixture_target.py` exercises all three verbs against the adev-migrations-eval canonical entity set (skip-if-absent guard).

Test integrity: assertions are strict (`== 42`, exact upstream lists, byte-for-byte JSONL comparison, exact metadata equality). No loose matchers, conditional skips (except the legitimate fixture skip-if-absent), or always-true assertions found.

## Cross-Repo Dependency Validation — N/A
- No workspace detected / no cross-repo depends-on references.

## Check 4: Constitution Compliance — PASS
- **Architecture boundaries** — PASS. No phase-contract schema, backend interface, or manifest change. Added two named error codes (`DEPENDENCY_CYCLE` re-exported from `lifecycle_errors`, `METADATA_SECRET_SUSPECTED` new) — within the autonomous "generalize a value into an extension point" lane.
- **Principle 2 (disk is truth; single writer)** — PASS. Every mutation routes through `InventoryStore.write()` (single writer); atomic temp+rename re-flush (`jsonl_io.py:65-82`); each invocation re-reads store fresh; no out-of-band edits.
- **Principle 6 (fail visibly)** — PASS. Cycle-creating edges (`DEPENDENCY_CYCLE`), missing targets (`ENTITY_NOT_FOUND`), out-of-bounds values (`INVALID_METADATA`), and suspected secrets (`METADATA_SECRET_SUSPECTED`) each fail with a named code and write nothing; validate-before-write ordering proven by the atomicity + cycle tests.
- **Principle 4 (credentials by name only)** — PASS. `_suspect_secret` (`write_cli.py:144-153`) rejects high-confidence literal-token patterns; env-var names are allowed (`test_env_var_name_is_allowed`). The suspected value is never echoed (error names the key only; `bound_echo` rule in `errors.py`).
- **Principle 3 (backend/tooling-agnostic)** — PASS. No vendor hardcoding; stdlib-only (`argparse`, `json`, `re`); cycle check via the generic `dependency_graph` / typed-node graph.
- **Principle 5 (no AI attribution)** — PASS. Scanned the 10 feature/chore commits — zero `Co-Authored-By`, `Generated with`, or AI-attribution trailers.
- **Coding standards** — PASS. snake_case Python; argv-style flags; `--dry-run`; structured JSON summary on stdout (`sort_keys=True`); named errors with uniform 0/2 exit-code map; path safety inherited from the store.

## Check 8: Boundary Compliance — PASS
- `governance/` exists but `governance/boundaries.yaml` is absent → PASS (no rules configured).

## Check 9: Transition Gates — N/A
- No `implement-to-validate` / `implement-to-merge` transitions configured in `governance/gates.yaml` → SKIP.

## Check 11: Visual Verification — N/A
- No UI files in the implementation diff (Python CLI + tests only) → SKIP ("No UI files in implementation diff — visual verification not applicable.").

---

**Summary:** 6 passed (1, 1.5, 1.6, 2, 4, 8), 2 not-applicable/skipped (9, 11). No failures, no warnings affecting the verdict. One non-blocking note: `adev report --type validator` emitted `DOMAIN_CONFIG_DEGRADED` (severity defaulted to warning because the lib resolves validate severity from the domain template rather than `governance/validate.yaml`) — does not affect the all-PASS aggregate.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, and 13 have been relocated by `check-set-restructure.spec.md` to `/adev:review-specs`, `/adev:hygiene` Audit Pass 20, `/adev:reconcile`, and the post-validate heuristic-extraction hook respectively.
