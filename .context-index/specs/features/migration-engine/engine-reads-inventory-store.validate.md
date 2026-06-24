# Validation Report: Engine reads topology from the inventory store

> **Date:** 2026-06-23
> **Spec:** .context-index/specs/features/migration-engine/engine-reads-inventory-store.spec.md
> **Plan:** .context-index/specs/features/migration-engine/engine-reads-inventory-store.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS
- Check 1a (fast): `.venv/bin/python -m pytest -q` — PASS (618 passed, 28 skipped; ~9-11s). The 28 skips are the rustworkx graph-backend path tests (optional dependency not installed) — expected.
- Check 1a (fast): `ruff check extensions/data-migration` — PASS ("All checks passed!")
- Check 1b (integration): no gates configured, skipped.
- Check 1c (e2e): no gates configured, skipped.

## Check 1.5: Source Manifest Verification — PASS
- `adev source-manifest verify` → "PASS — source manifest matches (sha: 14a53e5)".
- All 11 manifest files confirmed git-committed (commits 2eef8fb / 0784ba8 / 429a204 / 9280f85 / d7ac54a). No untracked/staged-only implementation files.

## Check 1.6: Code-Side Drift Warning — PASS
- `adev verify spec --check-drift` → `{"drifted":false}`. No drift flag set.

## Check 2: Spec Compliance — PASS
- **AC1 — `InventoryStoreSource` satisfies `EntitySource` + maps `StoreRecord`→`EntityRecord`**: PASS. `inventory/source.py:33-59` maps id/entity_type/upstreams/metadata with copied collections (`list(...)`/`dict(...)`). `test_inventory_source.py:24-58` asserts `isinstance(..., EntitySource)`, field mapping, and copy-isolation.
- **AC2 — read CLIs compute over the store**: PASS. `phase_ready.py:39-48` defaults to `InventoryStoreSource(args.project_root, args.store_dir)`; `phase_blocked` mirrors it; `project_status.py:122-126`. `--store-dir` (default `inventory`) added to each parser.
- **AC3 — `backend_projection` two sources, projects via `StatusSink`**: PASS. `backend_projection.py:240-288` — `project()` takes `desired_source` (store) + `current_source` (backend); `derive_desired_*` consume `desired_source`, `_current_*` consume `current_source`; writes via `StatusSink`. `test_backend_projection.py` updated to the two-source signature.
- **AC4 — `source.py` NOT in guard `_ALLOWLIST`**: PASS. `test_inventory_access_surface_guard.py:56-60` allowlist = {store.py, db.py, jsonl_io.py} only.
- **AC5 — empty/absent store → empty frontier, exit 0**: PASS. `source.py` returns `[]`; `test_inventory_source.py:61-62`; fixture test exercises the path; error table maps absent→exit 0.
- **AC6 — store read only via `InventoryStore` API; guard green**: PASS. `source.py:50,58` go through `InventoryStore(...).read()`; guard 7 passed.
- **AC7 — core algorithms unchanged**: PASS. `git diff main..HEAD -- dependency_graph.py` is empty (zero commits touch it); `derive_edges`/`detect_cycle`/`compute_ready`/`compute_blocked` byte-for-byte unchanged.
- **AC8 — fixture-target frontier over `adev-migrations-eval` store; gates pass**: PASS. `test_store_topology_fixture_target.py` seeds the eval entity set (3 staging + order_summary) into a real `InventoryStore`, exercises store-default `phase_ready`/`phase_blocked` against the real reference contract (gate-held excludes order_summary; gate-released admits it). Quality gates green.

Test integrity: assertions are strict and deterministic (exact-value equality on seeded data, real reference contract). No loose matchers, conditional skips, or weakened assertions observed.

Scope note (advisory, not a violation): the plan deliberately did NOT add `--store-dir` to `phase_backlog` — inspection confirms `phase_backlog.py` reads no topology source (no `load_entities`/`EntitySource`), only `--entity` + lifecycle log + contract. The spec's true intent ("CLIs that read topology") is satisfied by `phase_ready`/`phase_blocked`/`project_status`. Recorded in the plan's review note; consistent with "fail visibly / no dead flags".

## Check 4: Constitution Compliance — PASS
- **Architecture boundaries**: PASS. No phase-contract schema change, no backend-adapter interface change, no manifest schema break. New code is a store-backed `EntitySource` + source wiring (autonomous: generalizing wiring, adding tests).
- **Principle 2 (disk is truth / idempotency)**: PASS. Topology recomputed from the store every call; no engine-private state. `project()` idempotency diff (store-desired vs backend-current) preserved.
- **Principle 3 (inventory is system of record; backend downstream)**: PASS. Engine reads topology from the store; backend used only as projection sink + current-view diff. `project_status.py` never names a concrete backend (goes through `resolve_backend`).
- **Principle 6 (fail visibly)**: PASS. `StoreError` propagates out of `list_entities` (no catch+swallow) → engine wraps as `ENTITY_SOURCE_UNAVAILABLE`; empty store is a reported empty frontier, not a silent crash.
- **Single-writer / access-surface**: PASS. All store access routes through the `InventoryStore` API; guard green; `source.py` not allowlisted.
- **Credentials by name only (Principle 4)**: PASS. No inlined token/cookie/bearer literals in changed source.
- **No AI attribution (Principle 5)**: PASS. The 6 feature-branch commits carry zero `Co-Authored-By`/"Generated with"/AI-attribution trailers.
- **Coding standards**: PASS. snake_case Python, argv-style `--store-dir`/`--dry-run` flags, stdlib-first, named error codes, JSON summaries on stdout.

## Check 8: Boundary Compliance — PASS
- `governance/` exists but `governance/boundaries.yaml` is absent → no rules configured → PASS.

## Check 9: Transition Gates — N/A
- No `implement-to-validate`/`implement-to-merge` transitions defined in `governance/gates.yaml` → SKIP.

## Check 11: Visual Verification — N/A
- No UI files in the implementation diff (engine CLI behavior change only) → SKIP (Case A).

---

**Summary:** 7 passed, 0 failed, 2 skipped (Check 9 no transitions; Check 11 no UI). Implementation satisfies all 8 acceptance criteria, stays within charter scope, respects the constitution, and passes all quality gates.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, 13 have been relocated by `check-set-restructure.spec.md` to `/adev:review-specs`, `/adev:hygiene` Audit Pass 20, `/adev:reconcile`, and the post-validate heuristic-extraction hook.
