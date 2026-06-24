# data-migration — a reusable adev extension for data-pipeline migrations

`data-migration` packages two orchestration skills — **`migrate-bootstrap`**
(a set-level charter scaffolder) and **`migrate-orchestrate`** (a
state-machine-driven migration coordinator) — together with a generic
state-machine **engine**, an **inventory store** (the single source of truth for
entity topology + metadata, with read/write CLIs), and a **phase-contract**
template. Install it into any data-pipeline migration project, supply a handful of
project-specific drivers, and drive entities through their migration phases.

The extension is **vendor-neutral**: source system, source tech, cloud, target
framework, and task backend are all extension points behind documented
interfaces. The core resolves drivers through one map; it never implements them.

---

## Two-step install contract

Installing this extension is **two steps**, because adev's install machinery has
no channel for arbitrary script payloads. The two steps deliver disjoint halves
of the extension, and **both are required** for a runnable migration capability.

### Step 1 — `adev extension install`

```bash
adev extension install <path-to>/extensions/data-migration
```

This delivers everything `adev extension install` *can* carry through its
`provides.*` channels:

| Channel | Delivered |
|---|---|
| `provides.skills` | the two `SKILL.md` files (`migrate-bootstrap`, `migrate-orchestrate`) — registered as skills |
| `provides.domain-profile` | the `data-migration` domain profile (extends `data-engineering`) into `.context-index/domains/data-migration/` |
| `provides.governance` | read-only reviewers + a quality-gate, merged by `id` into `.context-index/governance/` |
| `provides.samples` | the golden reference phase contract into `.context-index/samples/` |

The install machinery copies **only** those recognized surfaces. It does **not**
copy the Python engine or the skills' helper scripts — there is no channel for
them. That gap is closed by step 2.

### Step 2 — `bin/install-engine.sh` (the engine bootstrap)

```bash
bash <path-to>/extensions/data-migration/bin/install-engine.sh <consumer-root>
```

This out-of-band bootstrap copies the parts `provides.*` cannot carry into the
consumer's `.context-index/scripts/`:

- the Python **state-machine engine** (`engine/` — `next_action.py`,
  `phase_ready.py`, `probe_phase.py`, `get_phase.py`, … plus `backends/`);
- the **inventory store** package (`engine/inventory/`) and its read/write CLIs
  (`engine/bin/inventory_query.py`, `engine/bin/inventory_write.py`);
- the skills' **helper scripts** (`migrate-bootstrap/bootstrap.py`,
  `migrate-orchestrate/orchestrate.py`);
- the **phase-contract template** (`contracts/migration-phases.yaml`).

It also appends an idempotent block to the consumer's `.gitignore` so the
**derived** inventory index (`inventory/inventory.db` + WAL/SHM) is never
committed — the canonical `inventory/inventory.jsonl` stays git-tracked.

Resulting layout in the consumer:

```
<consumer-root>/.context-index/scripts/
├── engine/                       # the runnable state-machine engine
│   ├── inventory/                # inventory store (JSONL truth + SQLite index)
│   └── bin/
│       ├── inventory_query.py    # read CLI  (ready/deps/show/metrics/lineage…)
│       └── inventory_write.py    # write CLI (set-metadata/add-dep/remove-dep)
├── skills/
│   ├── migrate-bootstrap/bootstrap.py
│   └── migrate-orchestrate/orchestrate.py
└── contracts/migration-phases.yaml
```

The installed skills invoke the engine from `.context-index/scripts/`.

**Properties of the bootstrap:**

- **Idempotent.** Re-running refreshes only engine-owned files in place — no
  duplication, and a re-run is a no-op diff. Files you own elsewhere under
  `scripts/` (e.g. a hand-written `my-custom.py`) are never touched.
- **Path-safe.** The consumer-root argument must be project-root-contained. A
  `..` component, an absolute escape, or a symlink whose target escapes the
  resolved root is rejected with `PATH_ESCAPE` **before** any copy.
- **Fail-fast with named error codes** (all exit non-zero, message to stderr):

  | Code | Condition |
  |---|---|
  | `MISSING_ARG` | consumer-root argument missing or empty |
  | `PATH_ESCAPE` | target escapes the consumer root (`..` / symlink / absolute) |
  | `NO_CONTEXT_INDEX` | `<consumer-root>/.context-index` absent — run `adev:init` / step 1 first |
  | `ENGINE_SOURCE_MISSING` | engine / helper scripts / contract missing in the extension tree |

- On success it prints a structured JSON summary on stdout (the resolved target
  and the copied roots).

> **Why two steps?** This is the *install-channel constraint*. `adev extension
> install` merges only `provides.*` surfaces (SKILL.md, recognized domain files,
> governance entries, samples). The engine is intentionally **not** smuggled
> through `provides.*` (the manifest asserts its absence); it ships via
> `bin/install-engine.sh`. Honoring this seam keeps the manifest schema-valid and
> the engine independently versionable.

---

## Extension points a consumer supplies

The engine is a thin, vendor-neutral core. A consuming project supplies the
**drivers** named in its phase contract's `SKILL_BY_PHASE` map. The engine
**resolves** these drivers and dispatches them, but **never implements** them —
on an unresolved driver it hard-stops rather than inventing a fallback.

The five extension points:

| Extension point | What the consumer supplies |
|---|---|
| **source-enumeration** driver | enumerate the source entities to migrate (e.g. the `ENUMERATE` phase's `enumerate_sources` driver) |
| **lineage** driver | derive `depends_on` edges between entities so the orchestrator walks them in topological order |
| **artifact-generation** driver | generate the target-framework artifacts for an entity (e.g. the `GENERATE` / `model_shape` drivers) |
| **CI** gating driver | gate a phase on the project's CI / build outcome (the `BUILD` / `build_target` driver) |
| **probe** drivers | the per-phase source-of-truth probes (`probe.command`) that tell the orchestrator a phase is already satisfied, so it can probe before dispatch |

These are the seams behind documented interfaces. New consumers write drivers;
they do **not** edit the engine. (See `contracts/migration-phases.yaml` for the
reference `entity_types` → `phases` → `driver` / `probe` shape to adapt.)

### Driver configuration — credentials by name only

A driver that talks to a source system or cloud references every credential by
**environment-variable name** — never an inlined token, cookie, or bearer value:

```yaml
# in your project's SKILL_BY_PHASE driver config — names only, no literals
phases:
  - name: ENUMERATE
    driver:
      name: enumerate_sources
      env:
        - SOURCE_API_TOKEN      # name only; the value is read from the environment
        - SOURCE_DB_PASSWORD    # never inline a literal secret here
```

The dispatcher reads `SOURCE_API_TOKEN` from the environment at run time. A
literal token, cookie, or `Authorization` value in a contract, prompt, or commit
is a constitutional violation.

---

## The inventory — single source of truth for topology + metadata

Every migration's entities, their `depends_on` topology, and any per-entity
**metadata** live in one place: the **inventory store**. `migrate-bootstrap`
populates it, the engine reads its readiness frontier from it, and you inspect or
mutate it through two CLIs. The task backend (beads / adev-native / json) is a
**downstream projection** — never the source of truth for topology.

### Where it lives

```
<consumer-root>/inventory/
├── inventory.jsonl     # canonical source of truth — GIT-TRACKED, one entity per line
└── inventory.db        # derived SQLite read index — GITIGNORE IT (regenerated from JSONL)
```

The JSONL is canonical (id-sorted, key-sorted, byte-stable) so it **merges
cleanly across branches** — the only possible conflict is two people editing the
*same* entity. The `.db` is a disposable read accelerator rebuilt from the JSONL
on any change (so a `git pull` is picked up automatically).

`bin/install-engine.sh` **adds the derived-index ignore block to your
`.gitignore` automatically** (idempotently). If you set the store up by hand,
add it yourself:

```gitignore
inventory/inventory.db
inventory/inventory.db-wal
inventory/inventory.db-shm
```

### How it gets populated

`/migrate-bootstrap` upserts every enumerated entity (`id`, `entity_type`,
`upstreams`, `metadata`) into the store **before** projecting to the task backend.
Subset runs (`--limit` / `--pipelines`) upsert only the carried entities and
preserve the rest; re-runs are idempotent (`--dry-run` writes nothing). You can
also seed/edit it directly with the write CLI below.

### Querying the inventory (read CLI)

```bash
python .context-index/scripts/engine/bin/inventory_query.py <verb> [id] \
    --project-root . --store-dir inventory
```

| Verb | Returns |
|---|---|
| `ready` | entities whose upstreams are all resolved — the dispatch frontier |
| `deps <id>` | the entity's declared dependency edges |
| `upstream <id>` / `downstream <id>` | direct (one-hop) neighbours |
| `requires <id>` | the full **transitive** upstream closure |
| `blockers <id>` | the upstreams not yet resolved |
| `show <id>` | the full record + node attributes (including `metadata`) |
| `metrics` | `{node_count, edge_count, ready_count, blocked_count}` |
| `lineage --format dot\|json` | a backend-neutral graph export (all ids escaped) |

Add `--attr key=value` (repeatable, AND-combined) to any set verb to filter by
metadata equality — keys/values are bound as SQLite parameters, so the filter is
injection-safe. Every verb emits JSON on stdout and uses uniform exit codes
(`0` success/no-op, `2` fail-fast; e.g. `ENTITY_NOT_FOUND` on a missing id).

```bash
$ inventory_query.py ready --store-dir inventory
{"ready": ["ingestion_pipeline:customers", "ingestion_pipeline:orders", "ingestion_pipeline:products"]}

$ inventory_query.py lineage --format dot --store-dir inventory   # pipe to Graphviz
digraph lineage { ... }
```

### Recording facts during a migration (write CLI)

```bash
python .context-index/scripts/engine/bin/inventory_write.py <verb> \
    --project-root . --store-dir inventory
```

| Verb | Effect |
|---|---|
| `set-metadata <id> key=value` | attach project data to an entity (value parsed as JSON when valid, else string) |
| `add-dep <from> <to>` | add a dependency edge — **rejects cycle-creating edges** (`DEPENDENCY_CYCLE`, nothing written) |
| `remove-dep <from> <to>` | remove a dependency edge |

All writes go through the store as a **single writer** (atomic temp-write +
rename → the JSONL is never left half-written), are idempotent, and honor
`--dry-run`. This CLI is the **only** sanctioned way for a driver to mutate the
inventory: a build-enforced guard fails the build if any code outside the store
module reads `inventory.db` / `inventory.jsonl` directly.

### The metadata bag

Each entity carries an open `metadata` dict — attach anything your project needs
(`migration_class`, `source_repo`, `schedule`, deployment status, …). The engine
treats it as **opaque** (it never branches on the keys); only your drivers and the
`--attr` filter interpret it. Because the JSONL is committed, put credentials in
metadata **by environment-variable name only** — never a literal secret.

### How the engine uses it

The frontier CLIs (`phase_ready`, `phase_blocked`, `project_status`) read topology
from the inventory store via a `--store-dir` flag (default `inventory/`), and
`migrate-orchestrate` dispatches that frontier. So `inventory_query ready` and the
orchestrator agree by construction — one source of truth, end to end. The engine
*projects* status + edges to your task backend, but never reads topology back from
it.

### Optional acceleration (rustworkx)

Graph algorithms run on a **pure-stdlib backend by default** — zero compiled
dependencies, so the extension installs anywhere. For large graphs you may install
the optional Rust-backed accelerator; it is selected automatically when present
and is never required for correctness (see `adrs/0001-rustworkx-optional-graph-backend.md`):

```bash
pip install rustworkx   # optional; stdlib fallback is always available
```

---

## Worked example — install + bootstrap + run against the eval fixture

The repo ships an evaluation fixture at `fixtures/adev-migrations-eval/` — a
small legacy → dbt migration project used to dogfood the extension end to end.

```bash
# 0. Start from a copy of the fixture (never mutate the committed tree).
cp -R fixtures/adev-migrations-eval /tmp/eval-consumer
cd /tmp/eval-consumer

# 1. Install the extension's provides.* surfaces (skills + domain + governance + samples).
adev extension install <path-to>/extensions/data-migration   # stamps .context-index/

# 2. Bootstrap the engine + inventory store CLIs + helper scripts + contract.
#    (also gitignores the derived inventory.db in the consumer, idempotently)
bash <path-to>/extensions/data-migration/bin/install-engine.sh /tmp/eval-consumer

# The engine is now runnable from the consumer's scripts dir:
python /tmp/eval-consumer/.context-index/scripts/engine/next_action.py --help

# 3. Adapt contracts/migration-phases.yaml to your entities + drivers, then
#    drive the migration with the installed skills:
#      /migrate-bootstrap     # enumerate → lineage → write inventory store → register
#      /migrate-orchestrate   # walk each entity through its phases (probe → dispatch)

# 4. Inspect the inventory the bootstrap populated (the derived DB is already gitignored by step 2):
python .context-index/scripts/engine/bin/inventory_query.py metrics --store-dir inventory
python .context-index/scripts/engine/bin/inventory_query.py ready   --store-dir inventory
python .context-index/scripts/engine/bin/inventory_query.py lineage --format dot --store-dir inventory
```

After step 2 the fixture's `.context-index/scripts/` holds a runnable engine and
the phase-contract template; a re-run of the bootstrap is a no-op diff. Supplying
the drivers documented above is sufficient to run a migration — no other
knowledge of the extension's internals is required.

---

## Quality gates

```bash
# Python engine + bootstrap tests
pytest -q

# Linter
ruff check .

# Bootstrap script lint (advisory, if shellcheck is installed)
shellcheck bin/install-engine.sh
```
