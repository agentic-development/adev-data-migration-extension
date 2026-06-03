# Validation Report: Live Spec — adev-native Adapter

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/task-backends/adev-native-adapter.spec.md
> **Plan:** .context-index/specs/features/task-backends/adev-native-adapter.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS

Sourced from the resolved domain/governance gate set and the constitution Quality Gates
(no `governance/gates.yaml`; the `software` domain default `npm test` is N/A for this
Python+Node library — the constitution's `pytest -q` / `ruff check .` are the authoritative
gates and were run instead).

- **Tests (`pytest`):** PASS — `extensions/data-migration/engine/backends/` → **71 passed, 0 skipped** with `ADEV_ROOT` set (board lib resolvable). Without `ADEV_ROOT` the 18 board-gated tests correctly `skipif`-skip (53 passed). The 4 board-gated conformance tests (factory resolution, `run_conformance` unchanged, eval-fixture round-trip + no-op re-run, fixture-on-disk) all pass.
- **Lint (`ruff check extensions/`):** PASS — "All checks passed!" (ruff 0.15.11).
- **Typecheck:** N/A — no separate typecheck command; the three role `Protocol`s are `runtime_checkable` and asserted by the conformance suite (`isinstance(be, BackendAdapter)`).

Pre-existing 4 failures inside `fixtures/adev-migrations-eval/` (missing `yaml` dep in the
submodule) are outside this spec's source roots and are not a gate failure for this spec.

## Check 1.5: Source Manifest Verification — PASS

- `adev source-manifest verify` → `PASS — source manifest matches (sha: 5d1a067)`.
- Git-tracked sub-check: all 9 manifest files are committed (commits `9b0e447`, `37a137c`, `6cd7172`). No untracked/staged-only implementation file.

## Check 1.6: Code-Side Drift Warning — PASS

- `adev verify spec --check-drift` → `{"drifted":false}`. No `drift_detected` flag set; source-manifest fallback also clean (sha matches).

## Check 2: Spec Compliance — PASS

All eight acceptance criteria verified against actual file reads:

- **Implements all three roles over `getIssueManager`/`tasks.json` per the mapping:** PASS — `adev_native.py:67-413` (`AdevNativeBackend`) implements `EntitySource` (`list_entities` :219), `StatusSink` (`upsert_status`:331, `set_blocked_reason`:358, `sync_edges`:377), `EntityRegistrar` (`register_entities`:264, `create_edges`:294). Board access is via the `shell=False` argv bridge `adev_native.py:103-110` → `adev_board_bridge.mjs`. The engine never imports `tasks.json` — only the Node bridge does, located by `ADEV_ROOT` name (`adev_board_bridge.mjs:70-90`).
- **`register_entities` keyed `<entity_type>:<slug>`, idempotent dedupe:** PASS — `adev_native.py:264-292` dedupes by keyed title (`existing` index, `unchanged` vs `created`). Test `test_register_entities_is_idempotent_no_duplicate_issues` (:124) asserts exactly one board issue after re-run.
- **`create_edges`/`sync_edges` converge downstream→upstream, no dup links:** PASS — `_create_edges_with_index` :301-327 dedupes by board dep id; `sync_edges` :377-413 computes add-missing/remove-stale to exactly the target set. Tests `test_create_edges_links_downstream_to_upstream_idempotent` (:142), `test_sync_edges_converges_add_missing_remove_stale` (:277) assert convergence + no duplicates.
- **`list_entities` reconstructs `EntityRecord`s (id, type, upstreams):** PASS — `:219-260` parses `entity_type` from the key and rebuilds `upstreams` from dependency links; excludes non-keyed issues. Tests `:181`, `:203`.
- **`upsert_status`/`set_blocked_reason` idempotent:** PASS — `:331-375` no-op on unchanged values; `upsert_status` clears stale `blocked-reason` when leaving `blocked`. Tests `:223`, `:254`.
- **Passes the adapter-conformance suite unchanged:** PASS — `test_conformance_suite_passes_unchanged` (`test_conformance_adev_native.py:58`) runs `run_conformance(make_adapter)` (imported unchanged) green.
- **Fixture-target round-trip + no-op re-run:** PASS — `test_eval_fixture_round_trip_and_noop_rerun` (`:75-115`) registers the four `adev-migrations-eval` entities + `stg_* → order_summary` edges, asserts upstreams, converges via `sync_edges`, and asserts the full re-run is a no-op (`created == []`, single `order_summary` issue). `test_eval_fixture_entities_exist_on_disk` (:118) guards the fixture against drift.
- **All quality gates pass; no constitutional violations:** PASS (see Checks 1 and 4).

**Test integrity:** assertions are strict (exact `set`/list equality, `== 1` link counts, exact error `code` + `exit_code`, `len(message) <= 128`, no-stack/no-token assertions). No loose matchers, conditional skips on assertions, or always-true predicates. Board-gated `skipif` is environment-correct, not assertion-weakening. Error code `INVALID_STATE` (not a separate `INVALID_REASON`) matches the spec's single-canonical-code requirement (`test_set_blocked_reason_...` :254).

## Cross-Repo Dependency Validation — N/A

No workspace detected and the spec has no cross-repo `depends-on` references.

## Check 4: Constitution Compliance — PASS

- **Architecture boundaries:** PASS — no schema/manifest/backend-interface change requiring approval; this is a new driver-side adapter behind the existing role `Protocol`s (`roles.py`), exactly the "new consumers supply drivers; they do not edit the engine" boundary. The factory's deferred `adev-native` slot is wired (`factory.py:52-73`); the role contract is untouched.
- **Non-negotiable principles:** PASS —
  - *Backend-/tooling-agnostic by contract:* the engine sees only the role Protocols; `tasks.json` is reached solely through the Node bridge seam.
  - *Disk + backend are the only truth / idempotency:* every op re-reads board state via `_issue_index`/`list`; re-runs are no-ops (verified by tests).
  - *Credentials by name only:* the adev lib is located by the `ADEV_ROOT` env-var **name** (`adev_native.py:85-87`, `adev_board_bridge.mjs:70`); the bridge sanitizes detail suffixes and never echoes a token/stack (`failProjection` :51-57, `_raise_bridge_error` :123-142).
  - *Fail visibly, named codes:* `STATUS_SINK_UNAVAILABLE`, `BACKEND_PROJECTION_ERROR` (≤128-char bounded suffix), `INVALID_STATE`, `INVALID_ENTITY_ID` — all exit 2, all in `errors.py`.
- **Coding standards:** PASS — snake_case Python, lowerCamel JS, `shell=False` argv (no string-join shelling), stdlib-first. Matches the constitution and the beads-adapter pattern referenced in the plan.

## Check 8: Boundary Compliance — N/A

No `governance/` directory configured — "No governance directory configured."

## Check 9: Transition Gates — N/A

No `governance/gates.yaml` transitions configured — "No transitions configured."

## Check 11: Visual Verification — N/A

No UI files in the implementation diff (Python `.py` + Node `.mjs` only) — visual verification not applicable.

---

**Summary:** 5 checks passed (1, 1.5, 1.6, 2, 4), 3 N/A (8, 9, 11). No failures.

> **Config note:** `.context-index/governance/validate.yaml` is absent (the project was never
> scaffolded with a validate registry for the `software` domain), so per-check validator events
> were emitted under the unknown-validator fallback (severity defaults to warning). Every verdict
> is PASS, so this does not affect the aggregate. Run `/adev:init` to scaffold `governance/validate.yaml`
> and `governance/gates.yaml` if registry-driven, domain-tuned gate execution is desired for future runs.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, and 13 have been
> relocated by `check-set-restructure.spec.md`. See `/adev:review-specs` (ADR/cross-cutting/specialist
> review, charter consistency), `/adev:hygiene` Audit Pass 20 (platform drift), `/adev:reconcile`
> (lifecycle reconciliation), and the post-validate heuristic-extraction hook.
