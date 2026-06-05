# Validation Report: beads Adapter

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/task-backends/beads-adapter.spec.md
> **Plan:** .context-index/specs/features/task-backends/beads-adapter.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS

Gates sourced from the constitution (`pytest -q` + `ruff check .`); no `governance/gates.yaml`
or domain-specific gate set is configured for this repo, and the bundled `software` domain gate is
a generic `npm test` placeholder that does not apply to this Python library — the constitution's
canonical Python gates were run instead.

- **Lint (`ruff check .`):** PASS — "All checks passed!" (exit 0)
- **Tests (`pytest -q`, repo-root uv `.venv`, Python 3.11.14):**
  - Spec source roots (`extensions/data-migration/engine/backends/`): **73 passed, 18 skipped** (exit 0).
  - The 18 skips are br-optional / board-gated `skipif` guards (real `br` absent in CI) — expected per the plan's review note.
  - Full-suite run also reports **4 failed** in `fixtures/adev-migrations-eval/tests/test_pipeline_smoke.py`
    (`ModuleNotFoundError: No module named 'yaml'` in the eval submodule). These are **pre-existing,
    outside this spec's source roots**, and caused by a missing optional dependency in the fixture
    submodule — not a gate failure for this spec. Not blocking.

Check 1a (fast): `ruff check .` — PASS · `pytest -q` (spec roots) — PASS (0.04s)

## Check 1.5: Source Manifest Verification — PASS

- `adev source-manifest verify` → "PASS — source manifest matches (sha: 9ef163a)".
- All 7 manifest files committed to git (verified via `git log --oneline -1 -- <file>`):
  `__init__.py`, `beads.py`, `factory.py`, `tests/fake_br.py`, `tests/test_beads.py`,
  `tests/test_conformance_beads.py`, `tests/test_factory.py`.

## Check 1.6: Code-Side Drift Warning — PASS

- `adev verify spec --check-drift` → `{"drifted": false}`. No drift flag set.

## Check 2: Spec Compliance — PASS

All 11 acceptance criteria verified against actual source + tests (file:line from reads):

- **Three roles over `br` with `shell=False` argv:** PASS — `default_br_invoker` calls
  `subprocess.run(["br", *argv], shell=False)` (`beads.py:94-99`); argv is always a list, never a
  string-join. Test `test_default_invoker_uses_argv_list_and_shell_false` (`test_beads.py:32-54`)
  asserts `shell is False` and argv is a `list`.
- **`register_entities` one epic per entity + dedupe by title+label:** PASS — `register_entities`
  creates an epic + `entity-type:` label per entity, reuses existing by title index
  (`beads.py:224-254`). Tests `test_register_entities_creates_one_epic_per_entity` /
  `test_register_entities_dedupes_by_title_label` (`test_beads.py:120-141`).
- **`create_edges`/`sync_edges` converge `br dep` downstream→upstream, no dups:** PASS —
  `_create_edges_with_index` dedupes against the live + in-batch graph (`beads.py:263-284`);
  `sync_edges` diffs want/have and adds missing / removes stale (`beads.py:333-362`). Tests
  `test_create_edges_downstream_to_upstream_and_dedupe`, `test_sync_edges_converges_add_remove_no_duplicates`.
- **`list_entities` reconstructs from epics + `br dep`:** PASS — `list_entities` rebuilds records,
  upstreams from the dep graph, projection fields from labels (`beads.py:188-220`). Test
  `test_list_entities_reconstructs_records_and_excludes_non_keyed` (excludes non-keyed epics).
- **`upsert_status`/`set_blocked_reason` idempotent label writes:** PASS — replaces prior
  `phase:`/`phase-state:` labels, clears stale `blocked-reason:` on leaving blocked, no-op when
  converged (`beads.py:288-331`, `_reconcile_labels` 374-387). Test
  `test_upsert_status_sets_and_replaces_labels_idempotently` asserts zero label mutations on
  unchanged re-call.
- **Passes the shared adapter-conformance suite unchanged:** PASS — `test_conformance_suite_passes_unchanged`
  imports `run_conformance` (`conformance.py:149`) and runs it against `BeadsBackend(invoker=FakeBr())`
  (`test_conformance_beads.py:54-56`).
- **Injectable invoker; missing `br` → `STATUS_SINK_UNAVAILABLE` (exit 2):** PASS — `BrInvoker`
  seam injected via ctor (`beads.py:121-122`); `FileNotFoundError` → `STATUS_SINK_UNAVAILABLE`
  (`beads.py:100-102`). Tests `test_missing_br_maps_to_status_sink_unavailable`,
  `test_backend_runtime_unavailable_when_br_missing` (asserts `exit_code == 2`).
- **Ids + label values validated BEFORE argv insertion (flag-injection blocked):** PASS —
  `validate_entity_id` runs up front in every write path; label values restricted to enumerated
  sets (`beads.py:228-230, 258-260, 296-297, 342-343`). `validate_entity_id` rejects leading-dash
  ids via regex (`types.py:89-92`). Tests `test_flag_injection_id_rejected_before_any_invoker_call`
  and `..._upstream_...` assert `INVALID_ENTITY_ID` raised with `fake.call_log == []` (zero argv
  reached the invoker). `BACKEND_PROJECTION_ERROR` detail bounded to 128 chars / single line
  (`_bound_detail` 79-82), asserted by `test_nonzero_br_exit_maps_to_projection_error_bounded`.
- **Fixture-target round-trip on `adev-migrations-eval` + no-op re-run:** PASS —
  `test_eval_fixture_round_trip_and_noop_rerun` registers the four `model:*` entities, creates the
  three `stg_* → order_summary` edges, asserts `list_entities` reconstructs upstreams, `sync_edges`
  to a reduced set converges, and a full re-run yields no duplicate epics/deps
  (`test_conformance_beads.py:59-96`). `test_eval_fixture_entities_exist_on_disk` guards the four
  `.sql` models — all four present on disk.
- **All quality gates pass; no constitutional violations:** PASS — see Check 1 + Check 4.

Test integrity: assertions are strict and deterministic (exact sets / `==`), the flag-injection
tests assert on `call_log == []`, and idempotency tests assert exact mutation absence — no loose
matchers, conditional skips (beyond the legitimate `skipif(shutil.which("br") is None)` real-`br`
smoke guard), or always-true assertions found.

## Cross-Repo Dependency Validation — N/A

No workspace detected; spec has no cross-repo `depends-on` references.

## Check 4: Constitution Compliance — PASS

- **Architecture boundaries:** PASS — task-backend adapter added behind the existing role
  Protocols; no engine module shells out to `br` (the seam is confined to `beads.py`). Factory
  registry slot replaced, no contract-schema change.
- **Non-negotiable principles:** PASS —
  - *Backend-agnostic by contract:* adapter implements only `EntitySource`/`StatusSink`/`EntityRegistrar`;
    the engine never references `br` (`beads.py` docstring + structure).
  - *Idempotency:* epics deduped by title+label, edges deduped, label reconciliation no-ops when
    converged.
  - *Credentials by name only:* `factory._make_beads` references any beads remote/auth by env-var
    NAME only; no inlined token (`factory.py:59-69`); `br` stderr sanitized + bounded to 128 chars,
    never leaking raw output (`beads.py:104-108`).
  - *Fail visibly:* `STATUS_SINK_UNAVAILABLE` / `BACKEND_PROJECTION_ERROR` / `INVALID_STATE` /
    `INVALID_ENTITY_ID` surfaced as named errors, never silent skips.
- **Coding standards:** PASS — snake_case Python, stdlib-first (`subprocess` only, no heavy deps),
  ruff-clean. No AI-attribution trailers in any of the three feature commits (verified via
  `git log --format=%b` — none found; principle 5 honored).

## Check 8: Boundary Compliance — N/A

No `governance/` directory configured — no boundary rules to evaluate.

## Check 9: Transition Gates — N/A

No `governance/gates.yaml` — no `implement-to-validate` / `implement-to-merge` transitions configured.

## Check 11: Visual Verification — N/A

No UI files in the implementation diff (Python engine + tests only) — visual verification not applicable.

---

**Summary:** 5 passed (Checks 1, 1.5, 1.6, 2, 4), 0 failed, 3 N/A (Checks 8, 9, 11). The
implementation satisfies every acceptance criterion, stays within charter scope, respects the
constitution, and passes all applicable quality gates. The 4 `fixtures/adev-migrations-eval/`
test failures are pre-existing (missing `yaml` dep in the submodule), outside this spec's source
roots, and non-blocking.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, and 13 have been
> relocated by `check-set-restructure.spec.md`. See `/adev:review-specs` (ADR / cross-cutting /
> specialist / charter-consistency review), `/adev:hygiene` Audit Pass 20 (platform drift),
> `/adev:reconcile` lifecycle-sync (lifecycle reconciliation), and the post-validate heuristics hook.
