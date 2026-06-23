# Validation Report: Typed-node InventoryGraph + chokepoint

> **Date:** 2026-06-23
> **Spec:** .context-index/specs/features/migration-inventory/typed-node-graph.spec.md
> **Plan:** .context-index/specs/features/migration-inventory/typed-node-graph.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS

Domain gates resolved (software, governance-overridden). Two fast-tier gates, severity error.

- Check 1a (fast): `.venv/bin/python -m pytest -q` — PASS (495 passed, 21 skipped, 8.39s)
- Check 1a (fast): `ruff check extensions/data-migration` — PASS ("All checks passed!")

No integration or e2e tier gates configured (skipped). All fast-tier gates green → proceed.

## Check 1.5: Source Manifest Verification — PASS

`adev source-manifest verify` → "PASS — source manifest matches (sha: 982c1c5)".
All 6 manifest files confirmed committed to git (git log -1 per file):
- `engine/inventory/__init__.py` (ebd60be), `engine/inventory/errors.py` (138fd9a),
  `engine/inventory/graph.py` (b73564e), `tests/test_inventory_graph.py` (b73564e),
  `tests/test_inventory_graph_fixture_target.py` (030ee39),
  `tests/test_inventory_graph_guard.py` (98bea0c).

## Check 1.6: Code-Side Drift Warning — PASS

`adev verify spec --check-drift` → `{"drifted": false}`. No drift flag set. Source-manifest
fallback also matched. Non-blocking.

## Check 2: Spec Compliance — PASS

All 8 acceptance criteria verified against actual source/test reads:

- **One entity node w/ id/entity_type/metadata attrs**: PASS — `graph.py:83-90` (node pass via
  chokepoint), accessors `graph.py:177-184`; `test_inventory_graph.py:121-135`.
- **Upstream → downstream→upstream edge; self-edge dropped**: PASS — edge pass `graph.py:93-95`,
  self-edge drop `graph.py:158-159`; `test_inventory_graph.py:138-147` (edge orientation) and
  `181-189` (self-edge → edge_count 0).
- **`_add_typed_node` rejects unknown type → INVALID_NODE_TYPE**: PASS — `graph.py:133-134`
  (`raise StoreError(INVALID_NODE_TYPE, node_type)`); `test_inventory_graph.py:68-79` asserts
  code + value, exit 2 via `errors.py:36,59`.
- **Grep guard fails build on chokepoint bypass, names location**: PASS —
  `test_inventory_graph_guard.py:74-96`; independently re-verified non-vacuous (guard returns
  `[]` on real source, flags an injected `self._nodes[x] = None` bypass with `line:text`).
- **Dangling upstream → placeholder via chokepoint + counted**: PASS — `graph.py:160-169`
  (placeholder materialized through `_add_typed_node` before edge), summary `graph.py:208-221`;
  `test_inventory_graph.py:192-204`, plus no-double-add `233-245`.
- **Tables & pipelines both entity, distinguished by entity_type attr**: PASS —
  `test_inventory_graph_fixture_target.py:75-99` (`types == {"entity"}`, distinct entity_types).
- **At least one check builds from adev-migrations-eval fixture**: PASS —
  `test_inventory_graph_fixture_target.py:59-72` ran (not skipped — fixture submodule present);
  4 entity nodes, 3 order_summary→staging edges, 0 placeholders.
- **Quality gates pass; no constitutional violations**: PASS — see Checks 1 and 4.

Test integrity: assertions are strict and deterministic (exact node/edge counts, exact id sets,
exact error codes; no loose matchers, no conditional skips beyond the legitimate fixture
skip-if-absent guard, no runtime-data assertions). Iterative construction proven by
`test_construction_is_iterative_on_deep_chain` (depth 2000, no RecursionError). `phase_event`
reserved-but-accepted verified by `test_add_typed_node_accepts_reserved_phase_event_type` with
no v1 producer (grep confirms only `entity`/placeholder construction in `graph.py`).

## Check 4: Constitution Compliance — PASS

- **Architecture boundaries**: PASS — new `graph.py` lives inside existing `engine/inventory/`
  package; no new services, tables, or runtime dependencies (stdlib-only:
  `dataclasses`/`typing`). No phase-contract/SKILL_BY_PHASE/manifest schema change.
- **Non-negotiable principles**: PASS.
  - *Principle 2 (disk is truth / idempotency)*: graph rebuilt from `store.read()` each
    construction, no private cross-call state (`graph.py:66-95`); purity test passes.
  - *Principle 3 (backend/tooling-agnostic, closed taxonomy)*: closed `NODE_TYPES` (`graph.py:39`)
    enforced by the single `_add_typed_node` chokepoint (`graph.py:133-134`); grep guard forbids
    bypass. No vendor/task-tracker kinds can become nodes; `entity_type` is an attribute not a kind.
  - *Principle 4 (credentials by name only)*: metadata is opaque and unechoed; fixture references
    a warehouse by env-var name `ENV_WAREHOUSE_NAME`, no literal secrets.
  - *Principle 5 (no AI attribution)*: scanned all 9 commits touching the spec's files — no
    `Co-Authored-By`/`Generated with`/Claude/Anthropic/🤖 attribution trailers.
  - *Principle 6 (fail visibly)*: dangling upstreams surfaced as placeholder nodes + counted in
    `build_summary` (`graph.py:208-221`); no silent drop/auto-vivify.
- **Coding standards**: PASS — snake_case Python, stdlib-first, named error code via `StoreError`
  exit-code-2 convention mirrored from the store; module docstrings document the chokepoint.

## Check 8: Boundary Compliance — PASS

`governance/boundaries.yaml` absent → no rules configured. PASS.

## Check 9: Transition Gates — N/A

No `implement-to-validate` / `implement-to-merge` transitions configured in `governance/gates.yaml`. SKIP.

## Check 11: Visual Verification — N/A

No UI files in the implementation diff (Python engine + tests only). SKIP — visual verification
not applicable.

---

**Summary:** 6 passed (1, 1.5, 1.6, 2, 4, 8), 2 N/A (9, 11). 0 failed. The implementation
satisfies every acceptance criterion, stays within charter scope, honors all six constitutional
principles (chokepoint + closed taxonomy structurally proven, grep guard non-vacuous, no
AI-attribution trailers), and passes all quality gates.
