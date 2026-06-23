# Validation Report: Inventory Store (JSONL source of truth + derived SQLite index + sync)

> **Date:** 2026-06-23
> **Spec:** .context-index/specs/features/migration-inventory/inventory-store.spec.md
> **Plan:** .context-index/specs/features/migration-inventory/inventory-store.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS
- Tests: PASS — `pytest -q` from `extensions/data-migration/engine/`: **296 passed, 18 skipped** in 3.58s (run via repo `.venv`).
- Lint: PASS — `ruff check .`: "All checks passed!"
- Typecheck: N/A — no typecheck gate configured (constitution Quality Gates list only `pytest -q` and `ruff check .`).

## Check 1.5: Source Manifest Verification — PASS
- `adev source-manifest verify` → "PASS — source manifest matches (sha: 4c459fa)".
- All 14 manifest files are committed to git (verified each via `git log --oneline -1 -- <file>`); none untracked/staged-only.

## Check 1.6: Code-Side Drift Warning — PASS
- `adev verify spec --check-drift` → `{"drifted":false}`. No drift flag set.

## Check 2: Spec Compliance — PASS
Verified against actual source reads (not plan checkboxes):
- **Canonical, byte-stable JSONL** (sorted keys, id-sort, trailing newline): PASS — `record.py:91-118` `to_canonical_json`/`to_canonical_jsonl`; test `test_inventory_record.py:60-94`.
- **Idempotent fast path (hash-gated no-op import/flush):** PASS — `store.py:130-178`, `db.py:96-111`; test `test_inventory_store.py:48-58` asserts DB mtime unchanged on re-import.
- **Deleted DB rebuilt on read:** PASS — `store.py:219-231`; test `test_inventory_store.py:61-69`.
- **JSONL change auto-imported (merge):** PASS — `store.py:130-138,225-226`; test `test_inventory_store.py:72-83`.
- **Atomic write, prior file intact on crash:** PASS — `jsonl_io.py:64-87` temp + `os.replace`; test `test_inventory_jsonl_io.py:82-93` patches `os.replace` to raise and asserts prior content survives + no `.tmp` residue.
- **Forward migrations idempotent + user_version:** PASS — `db.py:63-93`; tests `test_inventory_db.py:48-77`.
- **Records return `{id,entity_type,upstreams,metadata}`, metadata default `{}`:** PASS — `jsonl_io.py:51-60`, `db.py:131-151`; tests `test_inventory_db.py:93-111`, `test_inventory_record.py:142-147`.
- **`DUPLICATE_ENTITY_ID` naming id (no last-wins):** PASS — `store.py:47-53`; test `test_inventory_store.py:86-99`.
- **`INVALID_ENTITY_ID` grammar/control-char/length:** PASS — `record.py:37-59` (reuses `backends.types._ENTITY_ID_RE`); tests `test_inventory_record.py:96-128`.
- **`INVALID_METADATA` naming key:** PASS — `record.py:77-88`; test `test_inventory_record.py:131-139`.
- **`MALFORMED_JSONL` naming line number:** PASS — `jsonl_io.py:44-52`; tests `test_inventory_jsonl_io.py:43-62`.
- **Dangling upstream counted, not dropped (exit 0):** PASS — `store.py:56-64,151,158-159`; test `test_inventory_store.py:102-114`.
- **`PATH_ESCAPE` incl. symlinked leaf on write/db-open, writes nothing:** PASS — `store.py:83-122`; tests `test_inventory_path_safety.py:18-107` (dotdot, absolute, outside+inside symlinked db/jsonl leaf, wal/shm containment).
- **`--dry-run` writes nothing:** PASS — `store.py:163-165,192-195,206-207`; tests `test_inventory_store.py:117-123,178-187`.
- **Fixture-target round-trip + sync against `adev-migrations-eval`:** PASS — `test_inventory_fixture_target.py:58-96` (import builds DB, read returns upstreams, flush byte-identical, edges match topology; skips gracefully if submodule absent).
- **`.gitignore` ignores db/-wal/-shm:** PASS — `.gitignore:14-20`; test `test_inventory_store.py:129-133`.

Test integrity: assertions are strict and deterministic (exact equality, seeded known data, named error-code checks, byte-identical comparisons). No loose matchers, conditional skips, or never-failing assertions found.

## Cross-Repo Dependency Validation — N/A
- No workspace detected; no cross-repo `depends-on` references.

## Check 4: Constitution Compliance — PASS
- **Architecture boundaries:** PASS — no approval-gated boundary crossed. The deferred engine-read-realignment and `backends.EntityRecord.metadata` gates are untouched: a store-local `StoreRecord` is used (`record.py:62-74`); the only `backends.EntityRecord` reference is an explanatory docstring (`record.py:7`); no `EntitySource` rewiring in the package.
- **Non-negotiable principles:** PASS — P2 (disk-only truth/idempotency): hash-gated import + freshness probe, DB derived/regenerable (`store.py`); P3 (backend-agnostic, stdlib-first): stdlib `sqlite3`, generic `entity_type` column, no vendor names (`db.py:35-54`); P4 (credentials by name): metadata opaque, never inspected, fixtures use `ENV_WAREHOUSE_NAME` (`record.py:15-18`, `test_inventory_db.py:103`); P6 (fail visibly): named error codes + counted dangling upstreams (`errors.py`, `store.py:56-64`).
- **Coding standards:** PASS — single-writer chokepoint, atomic temp+rename into validated store dir (`jsonl_io.py:73`), path containment on all four paths via `safe_resolve` (`store.py:83-122`), `--dry-run`, structured JSON summary + uniform exit codes (`__main__.py`).

## Check 8: Boundary Compliance — PASS
- No `.context-index/governance/boundaries.yaml` configured (governance dir exists but no boundaries file).

## Check 9: Transition Gates — N/A
- No `implement-to-validate` / `implement-to-merge` transitions defined in `governance/gates.yaml`.

## Check 11: Visual Verification — N/A
- No UI files in implementation diff (library + CLI persistence layer; spec Visual Expectations: "None"). SKIP per trigger guard.

---

**Summary:** 8 passed, 0 failed, 2 N/A checks (Cross-repo, Check 9), 1 SKIP (Check 11 — no UI). Quality gates green (296 passed / 18 skipped, ruff clean). Source manifest matches; no drift; constitution + deferred-gate discipline upheld.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 11 (when no UI files), 12, and 13 have been relocated by `check-set-restructure.spec.md`. See `/adev:review-specs`, `/adev:hygiene` Audit Pass 20, `/adev:reconcile`, and the post-validate heuristic-extraction hook for the relocated concerns.
