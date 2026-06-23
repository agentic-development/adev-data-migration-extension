# Validation Report: Inventory read CLI (multi-verb query + --attr filter)

> **Date:** 2026-06-23
> **Spec:** .context-index/specs/features/migration-inventory/inventory-read-cli.spec.md
> **Plan:** .context-index/specs/features/migration-inventory/inventory-read-cli.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS
- **Check 1a (fast): `.venv/bin/python -m pytest -q`** — PASS — 550 passed, 28 skipped (~7.7s). The 28 skips are intentional: rustworkx-backend path tests SKIP because rustworkx is deliberately not installed (`ModuleNotFoundError` confirmed), and other skip-gated suites. None are inventory_query failures.
- **Check 1a (fast): `ruff check extensions/data-migration`** — PASS — "All checks passed!"

The four spec test modules (`test_inventory_query_cli.py`, `test_inventory_query_attr_injection.py`, `test_inventory_query_lineage_escaping.py`, `test_inventory_query_fixture_target.py`) run green: 37 passed. The fixture submodule IS checked out, so fixture-target tests executed (not skipped).

## Check 1.5: Source Manifest Verification — PASS
`adev source-manifest verify` → `PASS — source manifest matches (sha: d1165c0)`. All 8 listed files committed to git (verified per-file via `git log --oneline -1`); none untracked/staged-only.

## Check 1.6: Code-Side Drift — PASS
`adev verify spec --check-drift` → `{"drifted":false}`. Source-manifest fallback also clean.

## Check 2: Spec Compliance — PASS

All 9 acceptance criteria verified against actual source reads:

- **`ready` JSON array (topological)** — PASS. `query_cli.py:147-148` dispatches to `backend.ready()` (purely topological, NOT phase-gated `compute_ready`, per SA-1). Test `test_ready_is_topological` asserts exact `["table:a"]` on a seeded `c->b->a` chain.
- **`--attr key=value` equality filter, repeatable AND** — PASS. `query_cli.py:100-127` parses/validates (`_ATTR_KEY_RE = ^[a-zA-Z0-9_-]+$`), `store.py:219-251` `filter_ids_by_metadata` runs `json_extract(metadata, '$.' || ?) = ?` with key+value **bound as parameters**. Tests assert AND semantics and exact match sets with seeded data.
- **`show <id>` record + node attrs incl. metadata** — PASS. `query_cli.py:193-201` emits id/entity_type/upstreams/metadata/placeholder. `test_show_returns_record_and_attrs` asserts each field exactly.
- **`deps`/`upstream`/`downstream`/`blockers`/`requires` correct sets** — PASS. Distinct semantics: one-hop (`upstream`/`downstream`), transitive closure (`requires`→`ancestors`), declared edges (`deps`→record), unresolved subset (`blockers`). Tests assert exact lists distinguishing one-hop vs transitive (`test_upstream_is_one_hop` vs `test_requires_is_transitive_closure`).
- **`metrics` aggregate counts** — PASS. `query_cli.py:141-142` → `backend.metrics()`. `test_metrics_emits_pinned_shape` asserts the pinned key set and exact counts (3 nodes, 2 edges).
- **`lineage --format dot|json` valid backend-neutral graph** — PASS. `query_cli.py:234-267`; `_dot_escape` (lines 218-231) escapes `\`, `"`, newlines. Tests assert JSON parses back and DOT is a single escaped digraph.
- **Unknown verb/flag → exit 2; missing id → `ENTITY_NOT_FOUND` exit 2** — PASS. argparse raises `SystemExit(2)`; `_require_node` raises `StoreError(ENTITY_NOT_FOUND)` (exit 2). Tests assert exit codes.
- **`--dry-run` no writes** — PASS. `--dry-run` threaded into `InventoryStore(dry_run=...)`; reads are inherently read-only. `test_dry_run_writes_nothing` asserts exit 0.
- **Each verb has a fixture-target acceptance check** — PASS. `test_inventory_query_fixture_target.py` exercises all 9 verbs against the canonical `adev-migrations-eval` entity set + asserts known topology.

**Test integrity:** Assertions are strict and deterministic — exact-value comparisons against seeded fixtures (`== ["table:a"]`, `== {"table:a","table:b"}`), not loose matchers or `>= 0` patterns. Security tests assert injection payloads return empty sets / exit-2 without error. No conditional skips around assertions; no weakened tests.

## Check 4: Constitution Compliance — PASS
- **Architecture boundaries** — PASS. No engine contract, phase-schema, backend interface, or manifest schema changed. The CLI is a read-only view over already-landed store/graph/backend; adds one error constant (`ENTITY_NOT_FOUND`) and one read-only store method.
- **Non-negotiable principles** — PASS.
  - *Principle 2 (disk is truth / idempotency):* every invocation rebuilds store→graph→backend; no orchestrator state; reads are stateless (`query_cli.py:64-78`).
  - *Principle 3 (vendor-neutral):* `--attr` is generic over metadata; no `--country`/`--source-repo` project-specific flags.
  - *Principle 4 (credentials by name):* metadata values opaque, routed through `bound_echo` in errors; no literal tokens.
  - *Principle 6 (fail visibly):* `ENTITY_NOT_FOUND` probe-before-emit; no silent empty results on absent id.
  - **Injection-safety (confirmed):** `--attr` key validated to `[a-zA-Z0-9_-]+`; key AND value bound as SQLite parameters via `json_extract(metadata, '$.' || ?) = ?` — never string-concatenated. Verified `' OR 1=1 --` returns empty set, never errors (`test_attr_value_cannot_inject`, `test_filter_ids_by_metadata_is_parameter_bound`).
  - **Lineage escaping (confirmed):** `_dot_escape` neutralizes `"`, `\`, newlines; tests assert injection payload `x"]; malicious [label="y\n` is fully inert.
  - **Zero AI-attribution trailers (confirmed):** `git log` over the 6 feature commits + recent history shows no `Co-Authored-By: …Claude/Anthropic/AI`, no `Generated with`, no `🤖`, no `Author-type: ai`.
- **Coding standards** — PASS. snake_case Python; argv flags; `--dry-run`; structured JSON on stdout; named error codes; uniform exit codes (0/2); path safety inherited from `InventoryStore` (`PATH_ESCAPE`). stdlib-first (no heavy deps).

## Check 8: Boundary Compliance — PASS
No `governance/boundaries.yaml` configured → no rules to enforce.

## Check 9: Transition Gates — SKIP
No `implement-to-validate` / `implement-to-merge` transitions configured in `governance/gates.yaml`.

## Check 11: Visual Verification — SKIP
No UI files in implementation diff (pure Python CLI; JSON/DOT on stdout). Visual verification not applicable.

---

**Summary:** 6 passed (1, 1.5, 1.6, 2, 4, 8), 2 skipped (9 no transitions, 11 no UI). Quality gates green (550 passed / 28 skipped — rustworkx skips intentional), source manifest matches, no drift, all 9 acceptance criteria satisfied with strict tests, constitution honored (param-bound --attr injection-safe, lineage escaped, zero AI-attribution trailers).

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, 13 have been relocated by `check-set-restructure.spec.md` to `/adev:review-specs`, `/adev:hygiene` Pass 20, `/adev:reconcile`, and the post-validate heuristic hook.
