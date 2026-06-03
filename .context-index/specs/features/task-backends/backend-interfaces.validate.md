# Validation Report: Backend Interfaces — roles, data shapes, resolution, fake adapter, conformance suite

> **Date:** 2026-06-03
> **Spec:** .context-index/specs/features/task-backends/backend-interfaces.spec.md
> **Plan:** .context-index/specs/features/task-backends/backend-interfaces.plan.md
> **Overall Status:** PASS

---

## Check 1: Quality Gates — PASS

Project-declared gates (per constitution: `pytest -q`, `ruff check .`), scoped to this spec's
source root `extensions/data-migration/engine/backends/`.

- Tests: PASS — `pytest -q extensions/data-migration/engine/backends/tests/` → **50 passed** (0.02s)
- Lint: PASS — `ruff check extensions/data-migration/engine/backends/` → All checks passed
- Typecheck: N/A — no typecheck gate configured for this Python package

The resolved domain gate was the generic software-domain default `npm test`; this project has no
`package.json` and is a `uv`-managed Python library, so the constitution's `pytest`/`ruff` gates
were run as the authoritative quality gates.

**Out-of-scope (not this spec's gate):** The full-suite `pytest -q` shows 4 pre-existing failures in
`fixtures/adev-migrations-eval/tests/test_pipeline_smoke.py` — all `ModuleNotFoundError: No module
named 'yaml'`, a missing dependency in the eval-fixture submodule's own code. Those files lie
outside this spec's source roots (`extensions/`, per `manifest.yaml hygiene.source_roots`) and the
spec's `source-manifest`. They do not constitute a quality-gate failure for this implementation.

## Check 1.5: Source Manifest Verification — PASS

- `adev source-manifest verify` → `PASS — source manifest matches (sha: 07514c6)`
- Implementation-existence (git): all 12 manifest files are committed (each maps to a
  `feat(task-backends)`/`refactor(task-backends)` commit). No untracked/staged-only source.

## Check 1.6: Code-Side Drift — PASS

- `adev verify spec --check-drift` → `{"drifted": false}`. No drift flag set; spec reflects code.

## Check 2: Spec Compliance — PASS

All 8 acceptance criteria verified against the actual source (files read this run):

- **Three role interfaces + EntityRecord/DependencyEdge shapes** — PASS.
  `roles.py:42-79` defines `EntitySource.list_entities`, `StatusSink.{upsert_status,
  set_blocked_reason, sync_edges}`, `EntityRegistrar.{register_entities, create_edges}` as
  `runtime_checkable` Protocols plus the aggregate `BackendAdapter`. `types.py:52-79` defines
  `EntityRecord` (id, entity_type, upstreams, optional phase_status/state/blocked_reason) and the
  frozen `DependencyEdge(from_, to)`. Signatures match the normative block exactly.
- **`resolve_backend(config)` resolves fake/adev-native/beads; unknown → UNKNOWN_BACKEND exit 2** —
  PASS. `factory.py:43-61`: `fake` builds `FakeBackend`; `adev-native`/`beads` are recognized
  registry keys (deferred `NotImplementedError`, NOT unknown); unrecognized/missing name →
  `BackendError(UNKNOWN_BACKEND, name)` exit 2. Verified by `test_factory.py:17-36`.
- **Fake implements all three roles in-memory + records a call log** — PASS. `fake.py:32-137`
  holds entities/edges in dict/set, implements every role method, and appends every mutating call
  to `call_log`. `test_fake.py:90-112` asserts the call-log ordering and that `list_entities`
  (read-only) is not logged.
- **register_entities / create_edges idempotent (dedupe by id / {from,to})** — PASS.
  `fake.py:43-78` dedupes entities by id (reports `unchanged`) and edges by frozen-dataclass
  membership. `test_fake.py:135-167` covers re-register no-op, in-place update, duplicate-edge no-op.
- **sync_edges converges (add missing, remove stale) — not additive-only** — PASS.
  `fake.py:115-122` replaces the edge set with the target set. `test_fake.py:184-200` asserts both
  add-missing/remove-stale and empty-target full removal.
- **Malformed entity id → INVALID_ENTITY_ID exit 2 (bounded 128 chars)** — PASS.
  `types.py:82-92` `validate_entity_id` anchors `^[a-z][a-z0-9_]*:[a-z0-9_\-]+$`, echoes bounded to
  128 chars, raises `BackendError(INVALID_ENTITY_ID)` (exit 2). Enforced on every role method
  (`fake.py:47-49,69-70,89,108,118-119`). `test_fake.py:115-127` verifies across register/upsert/edge.
- **Adapter-conformance suite asserts the contracts and is reusable** — PASS. `conformance.py`
  `run_conformance(make_adapter)` runs 8 adapter-agnostic checks (round-trip, entity+edge dedupe,
  convergence, upsert idempotency, blocked-reason enumeration + INVALID_STATE, invalid-state,
  invalid-id) touching only role interfaces. `test_conformance_fake.py:44-46` runs it against the fake.
- **Fixture-target: round-trip the adev-migrations-eval entity set + stg_*→order_summary edges** —
  PASS. `test_conformance_fake.py:22-87` defines the four eval entities + three edges and round-trips
  register → list → create_edges → sync_edges → list, asserting convergence drops the stale edge.
- **All quality gates pass; no constitutional violations** — PASS (see Checks 1 and 4).

Test-integrity: assertions are strict (`==`/exact sets/exact codes + `exit_code == 2`), no loose
matchers, no conditional skips, no always-true assertions. The blocked-reason rejection asserts the
exact `INVALID_STATE` code (matching the spec's deliberate "no separate INVALID_REASON" decision).

## Cross-Repo Dependency Validation — N/A

No workspace detected and no cross-repo `depends-on` references.

## Check 4: Constitution Compliance — PASS

- **Architecture boundaries** — PASS. No new task-backend adapter interface change requiring
  approval (the role Protocols are the spec's defined surface); no engine vendor-hardcoding.
- **Non-negotiable principles** — PASS.
  - *Backend- and tooling-agnostic by contract:* consumers depend only on the role Protocols
    (`roles.py`); no Databricks/ADF/beads logic leaks into the engine. `adev-native`/`beads` are
    name-only registry keys with deferred factories.
  - *Disk + backend are the only truth / single-writer:* the fake persists and serves state; it
    never invents phase state. `INVALID_STATE` is raised for unknown-entity status writes.
  - *Fail visibly, never silently:* every failure is a named `BackendError` with exit code 2
    (`errors.py:24-37`); no silent truncation (id echo is bounded but visible).
  - *Credentials by name only:* `factory.py:24-28` documents adapter keys as connection settings
    "credentials by name only"; no inlined tokens anywhere in the package.
- **Coding standards** — PASS. snake_case Python; stdlib-only (dataclasses, enum, re, typing); no
  heavy deps; kebab-case backend names; named error codes.

## Check 8: Boundary Compliance — N/A

No `governance/` directory configured — no boundary rules to evaluate.

## Check 9: Transition Gates — N/A

No `governance/gates.yaml` transitions configured.

## Check 11: Visual Verification — N/A

No UI files in the implementation diff (Python library package only; spec's Visual Expectations
section: "Not applicable — library capability, no UI"). Playwright not relevant. SKIP per Case A.

---

**Summary:** 6 passed, 0 failed, 3 N/A checks (Cross-Repo, Boundaries, Transition Gates) + 1 N/A
visual. Quality gates green (50/50 scoped tests, ruff clean), source manifest verified, all spec
acceptance criteria satisfied, no constitutional violations. The 4 pre-existing eval-fixture
submodule failures (missing `yaml` dep) are out of scope and do not block.

---

> **Note for users comparing with historic reports:** Checks 3, 5, 6, 7, 10, 12, and 13 have been
> relocated by `check-set-restructure.spec.md`. See `/adev:review-specs` (ADR/cross-cutting/specialist/
> charter-consistency), `/adev:hygiene` Audit Pass 20 (platform drift), `/adev:reconcile`
> lifecycle-sync (lifecycle reconciliation), and the post-validate heuristic-extraction hook.
