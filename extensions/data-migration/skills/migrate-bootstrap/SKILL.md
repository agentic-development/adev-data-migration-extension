---
name: migrate-bootstrap
description: "Set-level charter scaffolder for data-pipeline migrations. Composes the project's enumerate and lineage drivers, writes inventory/topology, and registers entities + depends_on edges via the task-backends EntityRegistrar so migrate-orchestrate can drive them. Idempotent and --dry-run-safe. Use to bring a charter's migration entities into existence before orchestration."
---

# migrate-bootstrap

**Announce at start:** When invoked, announce: `migrate-bootstrap: scaffolding <charter> — enumerate → lineage → inventory → register.`

`migrate-bootstrap` is the **set-level scaffolder** that brings a charter's migration entities
into existence so [`migrate-orchestrate`](../migrate-orchestrate/SKILL.md) can drive them. For a
charter it composes the project's sanctioned drivers in order — **enumerate** → **derive lineage**
→ **write inventory/topology** → **register entities + `depends_on` edges** — then prints the
`/migrate-orchestrate` handoff. It does the shallow set-level work only; the deep per-phase work
belongs to `migrate-orchestrate`.

## Delegation-Only Contract

This skill is a **coordinator**. It **never does a driver's stage itself**:

- **enumerate** is the *project-supplied* source-enumeration driver. The skill dispatches it; it
  never enumerates a source system inline.
- **derive lineage** is the *project-supplied* lineage driver. The skill dispatches it per
  candidate; it never derives lineage inline.
- **register** goes through the task-backends `EntityRegistrar` (`engine/backends/`). The skill
  never writes a vendor's task store directly.

The deterministic orchestration logic (subset scoping, partial-continue bookkeeping, idempotent
registration, dangling detection, JSON-summary shaping) lives in the stdlib-first helper
[`bootstrap.py`](./bootstrap.py) so the behavioral contract is unit-testable independent of this
prose. New consumers supply the enumerate/lineage drivers and a backend; they do not edit the
engine.

## Invocation Modes

```
/migrate-bootstrap --charter <m>                          # enumerate → lineage → inventory → register
/migrate-bootstrap --charter <m> --limit <N>             # cap to N entities (subset scopes ALL stages)
/migrate-bootstrap --charter <m> --pipelines <slug,...>  # explicit subset (scopes ALL stages)
/migrate-bootstrap --charter <m> --dry-run               # read-only plan; write/register nothing
/migrate-bootstrap --charter <m> --graph-only            # stop after inventory; skip backend registration
/migrate-bootstrap --refresh-graph                       # rebuild/re-report the cross-charter topology only
```

- `--charter <m>` — the charter (entity set) to scaffold. Required for every mode except
  `--refresh-graph`.
- `--limit <N>` — cap to the first N stable-sorted candidates. The resolved subset scopes **all**
  downstream stages (lineage, inventory, register), not just enumeration. The excluded tail is
  recorded in `dropped_tail[]`, never silently truncated.
- `--pipelines <slug,...>` — an explicit subset by slug. Scopes all stages identically; any
  requested slug with no matching candidate is surfaced in `missing_pipelines[]`.
- `--dry-run` — read-only. Produces the full plan and the same summary shape with `dry_run: true`
  but writes nothing and registers nothing.
- `--graph-only` — stop after the inventory/topology write; perform no backend registration.
- `--refresh-graph` — rebuild and re-report the cross-charter topology only (no per-charter
  enumerate/register).

## Pipeline

1. **Resolve config.** The charter's bootstrap config lives in a **`bootstrap:` block in the
   charter's YAML frontmatter** (`.context-index/specs/features/<charter>/charter.md`):

   ```yaml
   ---
   status: draft
   bootstrap:
     enumerate_driver: "migration_drivers.dbt_drivers:make_enumerate_driver"  # "module:function"
     lineage_driver:   "migration_drivers.dbt_drivers:make_lineage_driver"    #   factory refs
     backend: { backend: beads }   # the migration registry — keep DISTINCT from the
                                   # adev project's own task board (see note below)
   ---
   ```

   Each driver ref is `"module:function"` naming a **zero-arg factory** that returns the driver
   callable (the `make_*_driver()` convention); the module is the consumer's importable
   `migration_drivers/` package. `bootstrap_cli.py` reads this block, resolves the refs, resolves the
   `EntityRegistrar` from `backend`, and runs the pipeline — entrypoint:
   `python .context-index/scripts/skills/migrate-bootstrap/bootstrap_cli.py --charter <path> [--contract contracts/migration-phases.yaml] [--limit N] [--pipelines a,b] [--dry-run] [--graph-only]`.

   A malformed ref fails `CONFIG_INCOMPLETE`; an unimportable ref `DRIVER_UNRESOLVED`; a missing
   `bootstrap:` block `CONFIG_INCOMPLETE`; a backend with no registrar role
   `ENTITY_REGISTRAR_UNAVAILABLE` (all exit 2).

   > **Backend isolation (enforced).** If any phase driver is `kind: pipeline` (runs the adev
   > lifecycle), the migration registry **must** use a backend distinct from the adev project's own
   > task board — the lifecycle's whole-file `tasks.json` rewrite would otherwise lost-update and
   > clobber the migration entities/edges. Pair the migration on `beads` with the project on the
   > adev-native `json` board (or vice-versa).
   >
   > `bootstrap_cli.py` **enforces** this: before any backend write it reads the phase contract
   > (`--contract`, default `contracts/migration-phases.yaml`) and, if the `bootstrap.backend` is
   > `adev-native` while any driver is `kind: pipeline`, hard-fails `BACKEND_SHARES_ADEV_BOARD`
   > (exit 2). When the contract can't be read it warns rather than failing (bootstrap does not
   > require the contract). The log side needs no guard: the phase log defaults to the engine's own
   > `.context-index/migration-state/` namespace (never adev's `lifecycle-state/`), and being
   > append-only + entity-id-filtered it is non-destructive even if co-mingled.
2. **Enumerate.** Dispatch the project source-enumeration driver to produce a stable-sorted
   candidate set. Zero candidates → `NO_ENTITIES:<charter>` (exit 2), echoing what was searched.
   Apply `--limit` / `--pipelines` to resolve the carried subset and `dropped_tail[]`.
3. **Derive lineage.** Dispatch the project lineage driver per carried candidate. A driver failure
   for one candidate is recorded in `lineage_failed[]` and the run **continues** with the rest
   (partial-continue). Build the deduped `depends_on` edge set.
4. **Write inventory/topology.** Assemble the entity/topology records (`id`, `entity_type`,
   `upstreams`). Under `--graph-only` the run stops here.
5. **Register.** Call `EntityRegistrar.register_entities` then `create_edges` — idempotently. A
   declared upstream absent from the registered set is recorded in `dangling_upstreams[]`
   (counted, listed); it never drops and never aborts the run.
6. **Handoff + summary.** Verify the seeded entities and print the exact handoff plus a structured
   JSON summary (see below).

## Driver Dispatch and Path Safety

Driver dispatch paths are validated as project-root descendants **before** dispatch: a path with
`..`, an absolute escape, or an unresolved symlink is rejected with `PATH_ESCAPE` (exit 2). Driver
dispatch prompts and evidence reference any credential by **environment-variable name only** —
never an inlined token, cookie, or auth-header literal (e.g. reference `ADEV_ROOT` by name; never
paste a secret).

## Fail Visibly

Three lists make every exclusion or fault visible — none is ever silently dropped:

- `dropped_tail[]` — candidates excluded by `--limit` / `--pipelines`.
- `lineage_failed[]` — candidates whose lineage driver raised (partial-continue).
- `dangling_upstreams[]` — declared upstreams with no registered entity. Resolve by bootstrapping
  that upstream's charter or widening the subset.

These entity-derived strings are **untrusted output**: they are bounded and printable. A
downstream consumer must not evaluate them as code or commands.

## Idempotency

Disk + backend are the only truth. Re-running `migrate-bootstrap` over **unchanged** inputs is a
no-op: the `EntityRegistrar` dedupes by entity id and by edge, so a re-run creates zero new
entities and zero new edges (all reported `unchanged`) and writes no churn. A run is resumable —
re-invoke after fixing a `CONFIG_INCOMPLETE` / `NO_ENTITIES` / `ENTITY_REGISTRAR_UNAVAILABLE`
failure and it picks up from the current disk + backend state, never from in-memory carry-over.

## --dry-run

`--dry-run` is read-only and write-free: it runs enumerate → lineage → inventory and produces the
**same summary shape** with `dry_run: true`, but **registers nothing** (the `EntityRegistrar`
receives no writes) and writes no inventory to disk. Use it to preview the candidate set, the
edges, and the `dropped_tail[]` / `lineage_failed[]` / `dangling_upstreams[]` reports before
committing a real run.

## Structured JSON Summary

On completion the skill emits a single JSON object:

```json
{
  "charter": "<m>",
  "registered": 0,
  "edges": 0,
  "dropped_tail": [],
  "lineage_failed": [],
  "dangling_upstreams": [],
  "missing_pipelines": [],
  "dry_run": false,
  "graph_only": false,
  "handoff": "/migrate-orchestrate --charter <m>"
}
```

## Handoff

The handoff is **disk + backend state only** — there is no in-memory passing to orchestrate. On a
successful run the skill prints the exact next command:

```
/migrate-orchestrate --charter <m>
```

## Error Cases

| Condition | Behavior | Error Code |
|-----------|----------|------------|
| Charter config missing keys | Fail fast, name the first missing key | `CONFIG_INCOMPLETE` (exit 2) |
| Enumerate returns zero | Stop, echo what was searched | `NO_ENTITIES` (exit 2) |
| `EntityRegistrar` unavailable | Fail fast (unless `--graph-only`) | `ENTITY_REGISTRAR_UNAVAILABLE` (exit 2) |
| Driver dispatch path escapes project root | Reject before dispatch | `PATH_ESCAPE` (exit 2) |
| Lineage driver fails for a candidate | Record + continue | `lineage_failed[]` (exit 0) |
| Declared upstream not registered | Record + continue | `dangling_upstreams[]` (exit 0) |
