# Live Spec: migrate-bootstrap skill

<!-- Live Spec within the migration-skills charter.
     Parent Charter: .context-index/specs/features/migration-skills/charter.md -->

---
charter: migration-skills
kind: skill
status: validated
risk_level: medium
milestone: v1
revision: 2
charter-revision: 2
created: 2026-06-03
updated: 2026-06-03
source-manifest:
  sha: "6cf0650"
  files:
    - extensions/data-migration/skills/migrate-bootstrap/SKILL.md
    - extensions/data-migration/skills/migrate-bootstrap/__init__.py
    - extensions/data-migration/skills/migrate-bootstrap/bootstrap.py
    - extensions/data-migration/skills/migrate-bootstrap/bootstrap_cli.py
    - extensions/data-migration/skills/migrate-bootstrap/tests/conftest.py
    - extensions/data-migration/skills/migrate-bootstrap/tests/fixtures/__init__.py
    - extensions/data-migration/skills/migrate-bootstrap/tests/fixtures/eval_charter_config.py
    - extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap.py
    - extensions/data-migration/skills/migrate-bootstrap/tests/test_bootstrap_cli.py
    - extensions/data-migration/skills/migrate-bootstrap/tests/test_fixture_target.py
  computed-at: "2026-06-08T15:28:10.724Z"
drift_detected: true
---

## Behavioral Contract

`migrate-bootstrap` is the **set-level scaffolder** that brings a charter's migration entities into
existence so `migrate-orchestrate` can drive them. For a charter it composes the project's sanctioned
drivers in order — **enumerate** (project source-enumeration driver) → **derive lineage** (project
lineage driver) → **write inventory/topology** → **register entities + `depends_on` edges** via the
task-backends `EntityRegistrar` — then prints the `/migrate-orchestrate` handoff. It does the shallow
set-level work only; the deep per-phase work belongs to `migrate-orchestrate`. It is idempotent and
`--dry-run`-safe, and it **never does a driver's work itself** — it dispatches the project drivers.

## Invocation Modes

```
/migrate-bootstrap --charter <m>                  # enumerate → lineage → inventory → register
/migrate-bootstrap --charter <m> --limit <N>      # cap to N entities (subset scopes ALL stages)
/migrate-bootstrap --charter <m> --pipelines <slug,...>   # explicit subset (scopes ALL stages)
/migrate-bootstrap --charter <m> --dry-run        # read-only plan; write/register nothing
/migrate-bootstrap --charter <m> --graph-only     # stop after inventory; skip backend registration
/migrate-bootstrap --refresh-graph                # rebuild/re-report the cross-charter topology only
```

## System Constitution Reference

- **Principle:** "Delegation-only orchestration … never does a phase's work itself." — bootstrap dispatches the project's enumerate/lineage drivers and the `EntityRegistrar`; it does not implement enumeration or lineage.
- **Principle:** "Disk + backend are the only truth … idempotency." — re-running over unchanged inputs registers no duplicates and writes no churn; resumable.
- **Principle:** "Fail visibly, never silently." — dropped tail (`--limit`), `lineage_failed[]`, and `dangling_upstreams[]` are counted + surfaced, never silent.
- **Principle:** "Credentials by name only" in any driver dispatch prompt.

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| Charter-config resolution | Read the charter's source/driver config; `CONFIG_INCOMPLETE` on missing keys | small |
| Enumerate stage | Dispatch the project source-enumeration driver → stable-sorted candidate set | medium |
| Subset scoping | `--limit`/`--pipelines` forward the resolved subset to ALL downstream stages | small |
| Lineage stage | Dispatch the project lineage driver per candidate; partial-continue on failure | medium |
| Inventory write | Write the entity/topology records (id, entity_type, upstreams) | medium |
| Register stage | `EntityRegistrar.register_entities` + `create_edges` (idempotent); dangling report | medium |
| Handoff + summary | Verify seeded entities; print `/migrate-orchestrate` handoff; structured JSON | small |
| Tests | dry-run, subset scoping, idempotency, dangling; **fixture-target** | medium |

## Acceptance Criteria

- [ ] For a charter, bootstrap runs enumerate → lineage → inventory → register in order, dispatching the **project-supplied** enumerate/lineage drivers (never implementing them).
- [ ] `--limit N` / `--pipelines <subset>` scope **all** stages (lineage, inventory, register) — not just enumeration; the dropped tail is recorded in `dropped_tail[]`, never silently truncated.
- [ ] A lineage-driver failure for one candidate is recorded in `lineage_failed[]` and the run continues (partial-continue).
- [ ] Entities + `depends_on` edges are registered via `EntityRegistrar` idempotently (re-run → zero duplicates).
- [ ] A declared upstream absent from the registered set is recorded in `dangling_upstreams[]` (counted, listed) — never dropped; never aborts the run.
- [ ] `--dry-run` writes nothing and registers nothing (read-only plan with the same summary shape, `dry_run: true`).
- [ ] `--graph-only` stops after inventory (no backend registration).
- [ ] On completion, bootstrap verifies the seeded entities and prints the exact `/migrate-orchestrate --charter <m>` handoff; emits a structured JSON summary.
- [ ] **Fixture-target (charter contract):** bootstrapping the `adev-migrations-eval` charter registers its legacy→dbt entities (`stg_customers/orders/products`, `order_summary`) and the `stg_* → order_summary` edges via the configured backend; a re-run is a no-op.
- [ ] All quality gates pass; no constitutional violations.

## Preconditions

- The charter's bootstrap config (source-enumeration + lineage driver references, backend) resolves; missing keys → `CONFIG_INCOMPLETE` (named).
- The task-backends adapter resolves (`EntityRegistrar` available), unless `--graph-only`.
- The handoff is **disk + backend state only** — no in-memory passing to orchestrate.

## Behaviors

- **When** invoked `--charter <m>`, **then** it resolves the charter config and dispatches the project source-enumeration driver to produce a stable-sorted candidate entity set.
- **When** the enumerate driver returns zero entities, **then** it stops with `NO_ENTITIES:<charter>` exit 2, echoing what was searched.
- **When** `--limit N` or `--pipelines <subset>` is given, **then** the resolved subset is forwarded to lineage, inventory, AND register; the dropped tail is recorded in `dropped_tail[]`.
- **When** the lineage driver fails for a candidate, **then** that candidate is added to `lineage_failed[]` and the run continues with the rest.
- **When** all carried candidates have lineage, **then** inventory/topology records are written and `EntityRegistrar.register_entities` + `create_edges` register them idempotently.
- **When** a declared upstream has no registered entity, **then** it is recorded in `dangling_upstreams[]` (counted, listed) and the run continues; the operator resolves it by bootstrapping that upstream's charter / widening the subset.
- **When** `--dry-run`, **then** the plan is printed and nothing is written/registered (`dry_run: true`).
- **When** `--graph-only`, **then** the run stops after the inventory write (no registration).
- **When** the run completes, **then** it prints the `/migrate-orchestrate --charter <m>` handoff and a structured JSON summary.

## Postconditions

- The backend holds one registered entity per carried candidate + the resolved `depends_on` edges; inventory/topology on disk matches.
- Re-running with the same inputs is idempotent (no duplicate entities/edges, no churn).
- On failure, exactly one named error; partial-continue faults are surfaced in the summary, never silent.
- Entity-derived strings in the JSON summary (`dropped_tail[]`, `lineage_failed[]`, `dangling_upstreams[]`) are **untrusted output** — bounded/printable; downstream consumers must not evaluate them as code/commands.

## Error Cases

| Condition | Expected Behavior | Error Code |
|-----------|-------------------|------------|
| Charter config missing keys | Fail fast, name the key | `CONFIG_INCOMPLETE` (exit 2) |
| Enumerate returns zero | Stop, echo what was searched | `NO_ENTITIES` (exit 2) |
| Lineage driver fails for a candidate | Record + continue | (`lineage_failed[]`, exit 0) |
| Declared upstream not registered | Record + continue | (`dangling_upstreams[]`, exit 0) |
| `EntityRegistrar` unavailable | Fail fast | `ENTITY_REGISTRAR_UNAVAILABLE` (exit 2) |
| Driver dispatch path escapes project root | Reject before dispatch | `PATH_ESCAPE` (exit 2) |
