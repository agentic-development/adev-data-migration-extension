# Implementation Plan: migrate-bootstrap skill

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-skills/charter.md
> **Spec:** .context-index/specs/features/migration-skills/migrate-bootstrap.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-03)
> **Platform:** adev extension (Claude Code plugin), Python 3.11+ / Node.js >=18, Markdown; pytest + node:test

**Goal:** Ship the `migrate-bootstrap` SKILL.md — a set-level charter scaffolder that composes the project's enumerate + lineage drivers, writes inventory/topology, and registers entities + `depends_on` edges via the task-backends `EntityRegistrar` — plus a small Python helper and a fixture-target acceptance test that drives `adev-migrations-eval`.

**Architecture:** The deliverable is a markdown skill (`extensions/data-migration/skills/migrate-bootstrap/SKILL.md`) that is delegation-only: it dispatches the project-supplied enumerate/lineage drivers and the `EntityRegistrar` (`extensions/data-migration/engine/backends/`), never implementing a stage itself. A thin stdlib-first Python helper module (`bootstrap.py`) carries the deterministic, testable orchestration logic the skill's CLI surface relies on (subset scoping, dangling/dropped-tail detection, idempotent registration, JSON summary shaping) so the behavioral contract is unit-testable independent of the markdown. The phase contract (`contracts/migration-phases.yaml`) and backend roles are consumed as-is — no schema changes. A pytest acceptance test bootstraps the `fixtures/adev-migrations-eval` charter against the in-process `FakeBackend`/adev-native `EntityRegistrar` and asserts the legacy→dbt entities and `stg_* → order_summary` edges register, with a re-run proving idempotency.

---

## File Structure

**Create:**
- `extensions/data-migration/skills/migrate-bootstrap/SKILL.md` — the deliverable skill: name+description frontmatter, announce-at-start line, invocation modes, Idempotency + `--dry-run` sections, the enumerate → lineage → inventory → register pipeline prose, error-code table, and the `/migrate-orchestrate` handoff.
- `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py` — stdlib-first helper carrying the deterministic orchestration logic: charter-config resolution (`CONFIG_INCOMPLETE`), subset scoping (`--limit`/`--pipelines` → `dropped_tail[]`), lineage partial-continue (`lineage_failed[]`), inventory/topology record assembly, idempotent registration via `EntityRegistrar`, dangling-upstream detection (`dangling_upstreams[]`), and JSON-summary shaping. Driver dispatch (enumerate/lineage) is an injected callable so the skill supplies project drivers and tests supply fakes.
- `extensions/data-migration/skills/migrate-bootstrap/tests/__init__.py` — test package marker.
- `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py` — unit tests for config resolution, subset scoping, partial-continue, idempotent registration, dangling detection, `--dry-run`, `--graph-only`, and the JSON summary shape (against `FakeBackend`).
- `extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py` — **fixture-target acceptance**: bootstrap the `adev-migrations-eval` charter; assert legacy→dbt entities (`stg_customers/orders/products`, `order_summary`) + `stg_* → order_summary` edges register; re-run is a no-op.
- `extensions/data-migration/skills/migrate-bootstrap/tests/fixtures/eval_charter_config.py` — minimal charter/driver config + fake enumerate/lineage drivers that read the `fixtures/adev-migrations-eval` tree (legacy `config.yaml` + dbt models) to produce the candidate set and lineage edges.

**Modify:**
- (none — backend roles and the phase contract are consumed unchanged)

**Reference (read, do not modify):**
- `extensions/data-migration/engine/backends/roles.py` — `EntityRegistrar.register_entities` / `create_edges`, `RegisterResult` / `EdgeResult` shapes (idempotency contract: `created` vs `unchanged`).
- `extensions/data-migration/engine/backends/types.py` — `EntityRecord`, `DependencyEdge`, `validate_entity_id`, the `<entity_type>:<slug>` id grammar.
- `extensions/data-migration/engine/backends/factory.py` — `resolve_backend(config)` to obtain the `EntityRegistrar`; `ENTITY_REGISTRAR_UNAVAILABLE` mapping.
- `extensions/data-migration/engine/backends/fake.py` — `FakeBackend` in-process registrar for tests.
- `extensions/data-migration/engine/path_safety.py` — project-root containment for driver dispatch paths (`PATH_ESCAPE`).
- `extensions/data-migration/contracts/migration-phases.yaml` — entity types (`ingestion_pipeline`, `transformation_pipeline`) the fixture entities map to.
- `.context-index/orientation/architecture.md` — extension layout and the "thin core + extension points" boundary.
- `fixtures/adev-migrations-eval/legacy/config.yaml`, `fixtures/adev-migrations-eval/dbt_project/models/` — the fixture-target enumerate/lineage source-of-truth.

## Context Packets

### Task 1 Context
- Spec: `.context-index/specs/features/migration-skills/migrate-bootstrap.spec.md` (Behavioral Contract; Error Cases: `CONFIG_INCOMPLETE`)
- Charter: `.context-index/specs/features/migration-skills/charter.md` (capability: `migrate-bootstrap` skill)
- Source files: `extensions/data-migration/engine/backends/factory.py` (full — `resolve_backend`/`BackendConfig`), `extensions/data-migration/engine/path_safety.py` (signatures)
- Constitution: Principles 3 (backend-agnostic), 4 (credentials by name)

### Task 2 Context
- Spec: criteria 1-2 (enumerate stage; subset scoping → `dropped_tail[]`); Behaviors (`NO_ENTITIES`)
- Source files: `extensions/data-migration/engine/backends/types.py` (full — `EntityRecord`, `validate_entity_id`)
- Carries Task 1's `bootstrap.py` config + injected enumerate-driver callable

### Task 3 Context
- Spec: criterion 3 (lineage partial-continue → `lineage_failed[]`); criterion 5 (`dangling_upstreams[]`)
- Source files: `extensions/data-migration/engine/backends/types.py` (`DependencyEdge`)
- Carries Task 2's candidate set + injected lineage-driver callable

### Task 4 Context
- Spec: criterion 4 (idempotent register via `EntityRegistrar`); criterion 7 (`--graph-only`); Postconditions
- Source files: `extensions/data-migration/engine/backends/roles.py` (full — `EntityRegistrar`, `RegisterResult`, `EdgeResult`), `extensions/data-migration/engine/backends/fake.py` (full)

### Task 5 Context
- Spec: criterion 6 (`--dry-run`); criterion 8 (handoff + JSON summary); Postconditions (untrusted-output bound)
- Carries Tasks 1-4 logic; assembles the structured summary + handoff string

### Task 6 Context
- Spec: criterion 9 (**fixture-target**); charter Quality Attributes "Fixture-target verification"
- Source files: `fixtures/adev-migrations-eval/legacy/config.yaml`, `fixtures/adev-migrations-eval/dbt_project/models/staging/*.sql`, `.../marts/order_summary.sql`
- Reference: `extensions/data-migration/contracts/migration-phases.yaml` (entity-type mapping)

### Task 7 Context
- Spec: full Invocation Modes, Behaviors, Postconditions, Error Cases tables
- Charter: capability description + handoff; Constitution Skills standard (frontmatter, announce, Idempotency + `--dry-run`)
- Source files: `bootstrap.py` (the CLI surface the SKILL.md documents)
- Orientation: `.context-index/orientation/architecture.md` (install surface delivers SKILL.md only)

## Parallelization

- Group A (sequential): Task 1 → Task 2 → Task 3 → Task 4 → Task 5 (all build up `bootstrap.py` — shared file)
- Group B (independent): Task 6 (fixture acceptance) — depends on Task 5's complete `bootstrap.py`, runs after Group A
- Group C (independent): Task 7 (SKILL.md) — no overlap with `bootstrap.py`; can run in parallel with Group A once the CLI surface from Task 1 is stable

Tasks within Group A run sequentially (shared `bootstrap.py`). Task 7 (markdown) may run concurrently with later Group A tasks.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Charter-config resolution + registrar wiring | small | unit | — | 4 create, 0 modify |
| 2 | Enumerate stage + subset scoping (dropped_tail) | medium | unit | Task 1 | 0 create, 2 modify |
| 3 | Lineage stage partial-continue + dangling detection | medium | unit | Task 2 | 0 create, 2 modify |
| 4 | Inventory write + idempotent register (graph-only) | medium | unit | Task 3 | 0 create, 2 modify |
| 5 | Handoff + structured JSON summary + dry-run | small | unit | Task 4 | 0 create, 2 modify |
| 6 | Fixture-target acceptance (adev-migrations-eval) | medium | integration | Task 5 | 2 create, 0 modify |
| 7 | Author SKILL.md (frontmatter, modes, idempotency) | medium | unit | Task 1 | 0 create, 1 modify |

## Strategy Summary

| Strategy | Tasks | Source |
|----------|-------|--------|
| unit | 6 | fallback |
| integration | 1 | detected (medium confidence) |

⚠ Low confidence assignments:
- Task 6: strategy=integration (detected — drives the on-disk `fixtures/adev-migrations-eval` tree). The fixture is vendored in-repo and the registrar runs in-process via `FakeBackend`, so NO external credentials or services are required; this is integration only in that it reads real fixture files. Verify before proceeding.

## Test Infrastructure Requirements

> These requirements must be satisfied before the fixture-target test can run.
> **Never record actual credential values in plan output or spec files — env var names only.**

### External Systems

| System | Required By | Strategy |
|--------|-------------|----------|
| Local fixture tree `fixtures/adev-migrations-eval` (vendored, in-repo) | Task 6 | integration |

No network, cloud, or database services are required: the `EntityRegistrar` runs in-process via `FakeBackend`, and the enumerate/lineage fake drivers read vendored fixture files.

### Credentials / Environment Variables

None. (If the adev-native registrar is exercised instead of `FakeBackend`, it resolves the adev lib via the `ADEV_ROOT` env-var NAME — name only, never inlined.)

### Pre-Provisioned State

- [x] `fixtures/adev-migrations-eval/` present in-repo (legacy `config.yaml` + dbt models) — already vendored.

### CI Configuration

Runs under the standard `pytest -q` gate from the engine workspace (no separate integration target needed since no external infra is involved).

## Task Structure

### Task 1: Charter-config resolution + registrar wiring [specialist: none]

**Charter capability:** `migrate-bootstrap` skill
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Create: `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py`
- Create: `extensions/data-migration/skills/migrate-bootstrap/tests/__init__.py`
- Create: `extensions/data-migration/skills/migrate-bootstrap/__init__.py`
- Test: `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Tests:** `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Context to load:**
- `extensions/data-migration/engine/backends/factory.py` (`resolve_backend`, `BackendConfig`)
- Spec Error Cases: `CONFIG_INCOMPLETE`, `ENTITY_REGISTRAR_UNAVAILABLE`

- [ ] **Write failing test** — `resolve_config` returns a normalized `BootstrapConfig` when the charter declares enumerate-driver, lineage-driver, and backend; raises `ConfigIncomplete` (named, exit-2 code `CONFIG_INCOMPLETE`) naming the first missing key; `resolve_registrar(config)` returns an `EntityRegistrar` via `resolve_backend`, and raises `EntityRegistrarUnavailable` (`ENTITY_REGISTRAR_UNAVAILABLE`) when the backend has no registrar role.
- [ ] **Verify test fails** — Run: `pytest -q extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`. Expected: FAIL — `cannot import name 'resolve_config'`.
- [ ] **Implement** — In `bootstrap.py`: `BootstrapConfig` dataclass; `resolve_config(charter_cfg)` with named errors carrying the missing key; `resolve_registrar(config)` wrapping `resolve_backend` and asserting the `EntityRegistrar` Protocol via `isinstance`. Error classes carry a stable `code` attribute. Stdlib-only.
- [ ] **Verify test passes** — Run the same command. Expected: PASS.
- [ ] **Commit** — Branch: `feat/migration-skills/migrate-bootstrap`
```bash
git add extensions/data-migration/skills/migrate-bootstrap/
git commit -m "feat(migration-skills): add migrate-bootstrap config resolution and registrar wiring"
```

### Task 2: Enumerate stage + subset scoping (dropped_tail) [specialist: none]

**Charter capability:** `migrate-bootstrap` skill
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Modify: `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py`
- Test: `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Tests:** `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Context to load:**
- `extensions/data-migration/engine/backends/types.py` (`EntityRecord`, `validate_entity_id`)
- Spec criteria 1-2; Behaviors `NO_ENTITIES`

- [ ] **Write failing test** — `enumerate_candidates(config, enumerate_driver, limit=None, pipelines=None)`: dispatches the injected enumerate driver, returns a **stable-sorted** candidate list; raises `NoEntities` (`NO_ENTITIES:<charter>`, exit 2) on empty; `--limit N` keeps the first N and returns the rest as `dropped_tail`; `--pipelines <subset>` filters to the named slugs and records non-matching requested slugs. Subset result is a single object the downstream stages consume (scopes ALL stages).
- [ ] **Verify test fails** — Run: `pytest -q .../tests/test_bootstrap.py -k enumerate`. Expected: FAIL — `enumerate_candidates` not defined.
- [ ] **Implement** — `enumerate_candidates(...)` in `bootstrap.py`: dispatch the injected callable (no enumeration implemented inline), stable-sort by id, validate ids via `validate_entity_id`, apply `limit`/`pipelines` producing `(carried, dropped_tail)`. Empty → `NoEntities` echoing what was searched.
- [ ] **Verify test passes** — Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/skills/migrate-bootstrap/
git commit -m "feat(migration-skills): enumerate stage with stable sort and subset scoping"
```

### Task 3: Lineage stage partial-continue + dangling detection [specialist: none]

**Charter capability:** `migrate-bootstrap` skill
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Modify: `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py`
- Test: `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Tests:** `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Context to load:**
- `extensions/data-migration/engine/backends/types.py` (`DependencyEdge`)
- Spec criteria 3, 5; Behaviors (lineage failure; declared upstream not registered)

- [ ] **Write failing test** — `derive_lineage(carried, lineage_driver)`: dispatches the injected lineage driver per candidate; a driver raising for one candidate adds it to `lineage_failed[]` and continues with the rest (partial-continue); returns each entity's `upstreams` + the `DependencyEdge` set. `detect_dangling(carried, edges)`: an edge whose upstream is absent from the carried/registered set is recorded in `dangling_upstreams[]` (counted, listed), never dropped, never aborts.
- [ ] **Verify test fails** — Run: `pytest -q .../tests/test_bootstrap.py -k "lineage or dangling"`. Expected: FAIL.
- [ ] **Implement** — `derive_lineage(...)` and `detect_dangling(...)` in `bootstrap.py`: per-candidate try/except recording `lineage_failed`; build the deduped `DependencyEdge` set; compute dangling upstreams against the carried id set. No lineage logic inlined — only dispatch + bookkeeping.
- [ ] **Verify test passes** — Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/skills/migrate-bootstrap/
git commit -m "feat(migration-skills): lineage partial-continue and dangling-upstream detection"
```

### Task 4: Inventory write + idempotent register (graph-only) [specialist: none]

**Charter capability:** `migrate-bootstrap` skill
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 3
**Files:**
- Modify: `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py`
- Test: `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Tests:** `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Context to load:**
- `extensions/data-migration/engine/backends/roles.py` (`EntityRegistrar`, `RegisterResult`, `EdgeResult`)
- `extensions/data-migration/engine/backends/fake.py` (`FakeBackend`)
- Spec criteria 4, 7; Postconditions (idempotency)

- [ ] **Write failing test** — `write_inventory(carried, edges)` returns the inventory/topology records (id, entity_type, upstreams) as plain data. `register(registrar, carried, edges, graph_only=False)`: when `graph_only` skips registration entirely; otherwise calls `EntityRegistrar.register_entities` then `create_edges`, returning `RegisterResult`/`EdgeResult`. A second `register` call over unchanged inputs yields zero `created` (all `unchanged`) — idempotency. Use `FakeBackend` as the registrar.
- [ ] **Verify test fails** — Run: `pytest -q .../tests/test_bootstrap.py -k "inventory or register or idempoten"`. Expected: FAIL.
- [ ] **Implement** — `write_inventory(...)` and `register(...)` in `bootstrap.py`. `graph_only` short-circuits before any registrar call. Registration order: entities then edges. Surface `created`/`unchanged` counts for the summary.
- [ ] **Verify test passes** — Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/skills/migrate-bootstrap/
git commit -m "feat(migration-skills): inventory write and idempotent entity+edge registration"
```

### Task 5: Handoff + structured JSON summary + dry-run [specialist: none]

**Charter capability:** `migrate-bootstrap` skill; Bootstrap→orchestrate handoff
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 4
**Files:**
- Modify: `extensions/data-migration/skills/migrate-bootstrap/bootstrap.py`
- Test: `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Tests:** `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Context to load:**
- Spec criteria 6, 8; Postconditions (untrusted-output bound on `dropped_tail[]`/`lineage_failed[]`/`dangling_upstreams[]`)

- [ ] **Write failing test** — `run_bootstrap(charter, *, enumerate_driver, lineage_driver, registrar, limit, pipelines, dry_run, graph_only)` orchestrates stages 2-4 and returns a structured summary dict with keys: `charter`, `registered`, `edges`, `dropped_tail[]`, `lineage_failed[]`, `dangling_upstreams[]`, `dry_run`, `graph_only`, `handoff`. The `handoff` string is exactly `/migrate-orchestrate --charter <m>`. With `dry_run=True`: nothing is registered (registrar receives no writes), summary has `dry_run: true` and the same shape. Entity-derived list values are bounded/printable strings (no control chars).
- [ ] **Verify test fails** — Run: `pytest -q .../tests/test_bootstrap.py -k "summary or dry_run or handoff"`. Expected: FAIL.
- [ ] **Implement** — `run_bootstrap(...)` wiring enumerate → lineage → inventory → register, gating writes on `dry_run`/`graph_only`; assemble the JSON-serializable summary; sanitize entity-derived strings (bound length, strip control chars). Compose the exact handoff command.
- [ ] **Verify test passes** — Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/skills/migrate-bootstrap/
git commit -m "feat(migration-skills): structured JSON summary, dry-run safety, and orchestrate handoff"
```

### Task 6: Fixture-target acceptance (adev-migrations-eval) [specialist: none]

**Charter capability:** `migrate-bootstrap` skill; **Fixture-target verification (charter-level)**
**Strategy:** integration (source: detected, confidence: medium)
**Depends on:** Task 5
**Files:**
- Create: `extensions/data-migration/skills/migrate-bootstrap/tests/fixtures/eval_charter_config.py`
- Test: `extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py`

**Tests:** `extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py`

**Context to load:**
- `fixtures/adev-migrations-eval/legacy/config.yaml`, `fixtures/adev-migrations-eval/dbt_project/models/staging/*.sql`, `.../marts/order_summary.sql`
- `extensions/data-migration/contracts/migration-phases.yaml` (entity-type mapping)
- Spec criterion 9; charter Quality Attributes "Fixture-target verification"

- [ ] **Write failing test** — `eval_charter_config.py` exposes a charter config + fake enumerate/lineage drivers that read the vendored `adev-migrations-eval` tree (legacy ingestion sources → `ingestion_pipeline`; dbt staging/marts models → `transformation_pipeline`) and derive `stg_* → order_summary` edges. `test_fixture_target.py` runs `run_bootstrap` against a `FakeBackend` registrar and asserts: entities `stg_customers`, `stg_orders`, `stg_products`, `order_summary` register; the three `stg_* → order_summary` `depends_on` edges register; `dangling_upstreams` is empty for the full set; a second `run_bootstrap` over the same backend creates zero new entities/edges (no-op).
- [ ] **Verify test fails** — Run: `pytest -q .../tests/test_fixture_target.py`. Expected: FAIL — fixture config module missing.
- [ ] **Implement** — Author `eval_charter_config.py` (deterministic readers over the fixture files, ids in `<entity_type>:<slug>` grammar) and the acceptance test asserting registration, edges, empty-dangling, and idempotent re-run.
- [ ] **Verify test passes** — Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/skills/migrate-bootstrap/tests/
git commit -m "test(migration-skills): fixture-target acceptance bootstrapping adev-migrations-eval"
```

### Task 7: Author SKILL.md (frontmatter, modes, idempotency) [specialist: none]

**Charter capability:** `migrate-bootstrap` skill (the install-delivered deliverable)
**Strategy:** unit (source: fallback, confidence: high) — verified by a structure assertion in the test suite
**Depends on:** Task 1
**Files:**
- Create: `extensions/data-migration/skills/migrate-bootstrap/SKILL.md`
- Test: `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py` (add a `test_skill_md_structure` that asserts the file's required sections)

**Tests:** `extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py`

**Context to load:**
- Spec Invocation Modes, Behaviors, Error Cases tables; the `bootstrap.py` CLI surface (Tasks 1-5)
- Constitution Skills standard: name+description frontmatter, announce-at-start line, explicit invocation modes, Idempotency + `--dry-run` sections
- `.context-index/orientation/architecture.md` (install surface delivers SKILL.md only)

- [ ] **Write failing test** — `test_skill_md_structure`: parse `SKILL.md`, assert YAML frontmatter has `name: migrate-bootstrap` + a non-empty `description`; assert presence of an announce-at-start line, an "Invocation Modes" section listing all six modes (`--charter`, `--limit`, `--pipelines`, `--dry-run`, `--graph-only`, `--refresh-graph`), an "Idempotency" section, and a "--dry-run" section; assert no inlined credential literal (only env-var names).
- [ ] **Verify test fails** — Run: `pytest -q .../tests/test_bootstrap.py -k skill_md`. Expected: FAIL — `SKILL.md` missing.
- [ ] **Implement** — Author `SKILL.md`: frontmatter (`name`, `description`); announce-at-start line; "Invocation Modes" (all six); the enumerate → lineage → inventory → register pipeline prose (delegation-only — dispatches project drivers + `EntityRegistrar`, never implementing a stage); Error Cases table (`CONFIG_INCOMPLETE`, `NO_ENTITIES`, `ENTITY_REGISTRAR_UNAVAILABLE`, `PATH_ESCAPE`); `lineage_failed[]`/`dangling_upstreams[]`/`dropped_tail[]` fail-visibly reporting; Idempotency + `--dry-run` sections; the exact `/migrate-orchestrate --charter <m>` handoff. Credentials by name only.
- [ ] **Verify test passes** — Expected: PASS.
- [ ] **Commit**
```bash
git add extensions/data-migration/skills/migrate-bootstrap/SKILL.md extensions/data-migration/skills/migrate-bootstrap/tests/
git commit -m "feat(migration-skills): author migrate-bootstrap SKILL.md with invocation modes and idempotency"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/` so the engine `backends` package and the skill tests are both on the path)
- Lint passes: `ruff check .`
- All acceptance criteria from `migrate-bootstrap.spec.md` satisfied (9 criteria)
- **Fixture-target (non-negotiable charter contract):** `pytest -q extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py` registers the `adev-migrations-eval` legacy→dbt entities + `stg_* → order_summary` edges and proves the re-run no-op.
- Constitution checks: delegation-only (no enumeration/lineage logic inlined — drivers are injected callables); credentials by name only in any dispatch prose; no AI-attribution trailers in commits.

### Review notes addressed (PASS_WITH_NOTES)

- SKILL.md carries name+description frontmatter, an announce-at-start line, explicit invocation modes, and Idempotency + `--dry-run` sections (Task 7) — enforced by a structure test.
- The fixture-target acceptance check drives `fixtures/adev-migrations-eval` (Task 6) per the charter mandate.
- The engine `next_action`/`phase_*`/`get_phase`/`stamp` CLIs and the backend roles (`EntityRegistrar`/`EntitySource`/`StatusSink`) are consumed as already-implemented dependencies — no engine/backend edits in this plan.
