# adev-data-migration-extension

A generic, reusable [adev](https://agentic-dev.org) extension for **data-pipeline migrations**.

It packages two orchestration skills — **`migrate-bootstrap`** (a set-level charter scaffolder) and
**`migrate-orchestrate`** (a state-machine-driven migration coordinator) — together with a
vendor-neutral **state-machine engine**, a **phase-contract** template, and a **migration domain
profile**. Install it into any data-pipeline migration project, supply a handful of project-specific
drivers, and drive your entities through their migration phases.

The core is **vendor-neutral by contract**: source system, source tech, cloud, target framework, and
task backend are all extension points behind documented interfaces. The engine *resolves and
dispatches* the drivers named in your phase contract — it never implements them. On an unresolved
driver it hard-stops rather than inventing a fallback.

> Looking for the deep reference (install-contract internals, extension-point interfaces, driver
> config, worked example against the bundled eval fixture)? See
> **[`extensions/data-migration/README.md`](extensions/data-migration/README.md)**. This page is the
> task-oriented quick start.

---

## What gets installed

| Surface | Where it lands in the consumer | Delivered by |
|---|---|---|
| `migrate-bootstrap` + `migrate-orchestrate` skills | registered adev skills | Step 1 (`provides.skills`) |
| `data-migration` domain profile (extends `data-engineering`) | `.context-index/domains/data-migration/` | Step 1 (`provides.domain-profile`) |
| read-only governance (2 spec reviewers + a parity quality-gate) | `.context-index/governance/` (merged by id) | Step 1 (`provides.governance`) |
| golden reference phase contract | `.context-index/samples/` | Step 1 (`provides.samples`) |
| Python **engine** + skills' **helper scripts** + **phase-contract template** | `.context-index/scripts/` | Step 2 (`install-engine.sh`) |

Installation is **two steps** because adev's install machinery has no channel for arbitrary script
payloads — the engine ships out-of-band. Both steps are required for a runnable capability.

---

## Prerequisites

- **adev ≥ 0.27.0** (the framework / plugin) — `adev extension install` lives here.
- **Python ≥ 3.11 with PyYAML** — the engine's one runtime dependency (`pip install pyyaml`).
- **Node.js ≥ 18** — adev interop and the adev-native task-backend bridge.
- *(optional)* **beads (`br`)** — only if you choose the beads task backend instead of the
  adev-native one.
- **An adev-initialized project** — the consumer must already have a `.context-index/` (at minimum
  `.context-index/manifest.yaml`). Both install steps *stamp/extend* it; **neither creates it**. If
  the project isn't on adev yet, run `/adev:init` (`--brownfield` over existing code) **first** — see
  the walkthroughs below.

---

## Installation — the two scripts

Run both from your migration project's root (referred to below as `<project-root>`).

> **Prerequisite:** the project must already be adev-initialized (`.context-index/manifest.yaml`
> present). Both steps below fail fast otherwise — `adev extension install` errors trying to stamp a
> missing `.context-index/manifest.yaml`, and `install-engine.sh` exits `NO_CONTEXT_INDEX`. If you're
> starting from a project that doesn't use adev yet, run `/adev:init` (`--brownfield`) first — see the
> [new-project](#use-in-a-new-migration-project-greenfield) and
> [existing-project](#add-to-an-existing-migration-project-brownfield) walkthroughs.

### Step 1 — install the extension surfaces

```bash
adev extension install /path/to/extensions/data-migration
```

Copies and registers everything `adev extension install` *can* carry: the two skills, the domain
profile, the read-only governance entries (merged by `id` — your existing entries win on collision,
new ids are appended; non-destructive), and the golden sample.

### Step 2 — bootstrap the engine

```bash
bash /path/to/extensions/data-migration/bin/install-engine.sh <project-root>
```

Copies the Python engine, the skills' helper scripts (`bootstrap.py` / `orchestrate.py`), and
`contracts/migration-phases.yaml` into `<project-root>/.context-index/scripts/`. It is **idempotent**
(re-runs refresh engine-owned files in place; your own files under `scripts/` are never touched),
**path-safe** (rejects `..`, absolute escapes, and symlink escapes with `PATH_ESCAPE` before any
copy), and **fail-fast** with named error codes (`MISSING_ARG`, `NO_CONTEXT_INDEX`,
`ENGINE_SOURCE_MISSING`). On success it prints a JSON summary.

Verify and install the engine dependency:

```bash
pip install pyyaml   # the engine's one dependency
python <project-root>/.context-index/scripts/engine/next_action.py --help
```

---

## Use in a NEW migration project (greenfield)

```bash
# 1. Create the project and scaffold its adev context-index.
mkdir my-migration && cd my-migration
#    Run the /adev:init skill to scaffold .context-index/ (interactive).

# 2. Install the extension (both steps), pointing the bootstrap at this project.
adev extension install /path/to/extensions/data-migration
bash /path/to/extensions/data-migration/bin/install-engine.sh .
pip install pyyaml

# 3. Author your phase contract from the shipped reference.
cp .context-index/samples/migration-phases.reference.md \
   .context-index/scripts/contracts/migration-phases.yaml
#    Edit it: entity_types → ordered phases → per-phase `driver` (the SKILL_BY_PHASE
#    binding) and `probe` (the source-of-truth check that lets the orchestrator
#    "probe before dispatch").
```

4. **Choose a task backend.** Set `tasks.backend` in `.context-index/manifest.yaml` to `json`
   (adev-native) or `beads`. Both adapters satisfy the same interface; pick what your team already
   uses.

5. **Write your five project drivers** (the extension points). These are the only project-specific
   code you write — the engine calls them, never replaces them:

   | Extension point | What you supply |
   |---|---|
   | source-enumeration | enumerate the source entities to migrate |
   | lineage | derive `depends_on` edges so entities advance in topological order |
   | artifact-generation | generate the target-framework artifacts for an entity |
   | CI gating | gate a phase on your build/CI outcome |
   | probes | per-phase source-of-truth checks (`probe.command`) |

   Reference every credential **by environment-variable name only** — never an inlined token.

6. **Run the migration:**

   ```text
   /migrate-bootstrap     # enumerate → lineage → write inventory → register entities + depends_on edges
   /migrate-orchestrate   # walk each entity through its phases: probe → dispatch driver → record by re-read
   ```

   Both are idempotent and `--dry-run`-safe. `migrate-orchestrate` supports `--charter <m>`,
   `--entity <id>`, `--resume`, `--until <PHASE>`, and `--max-parallel <N>` (parallel by the
   dependency graph).

---

## Add to an EXISTING migration project (brownfield)

The installer is **non-destructive**: governance merges by id (your values win), the engine is
sandboxed under `.context-index/scripts/` (it won't touch your code), and the skills are additive.
Both install scripts and both skills are idempotent and `--dry-run`-safe — safe to re-run.

### Case A — the project already uses adev (has `.context-index/`)

```bash
cd <existing-project-root>

# 1. Install both halves. Governance merges by id; the engine lands under
#    .context-index/scripts/ without disturbing existing files.
adev extension install /path/to/extensions/data-migration
bash /path/to/extensions/data-migration/bin/install-engine.sh .
pip install pyyaml
```

2. **Adapt the phase contract to your existing entities.** Start from
   `.context-index/samples/migration-phases.reference.md` and model your real entity types, phase
   order, and existing tooling steps as phases.

3. **Wrap your existing tooling as drivers** — don't rewrite it. Whatever already enumerates sources,
   derives lineage, or builds targets becomes the `driver` named in `SKILL_BY_PHASE`. The engine
   dispatches your scripts; it doesn't replace them.

4. **Match the task backend** to what you already run (`beads` if you use `br`, otherwise `json`).

5. **Roll out incrementally.** `/migrate-bootstrap --dry-run` to preview the entity/edge set, then
   bootstrap a subset before widening; `/migrate-orchestrate --dry-run` to see the frontier and
   resolved drivers before any dispatch; `--until <PHASE>` to advance everything to a checkpoint.

### Case B — the project does not use adev yet

```bash
cd <existing-project-root>
#    Run the /adev:init skill with --brownfield to scaffold .context-index/
#    over the existing repo without disturbing your code.
```

Then follow **Case A** from step 1.

---

## Verify / sanity-check (in the consumer)

```bash
# engine is runnable from the consumer's scripts dir
python .context-index/scripts/engine/next_action.py --help

# preview before any mutation — nothing is dispatched
/migrate-bootstrap --dry-run
/migrate-orchestrate --dry-run
```

> **Skill naming.** This extension's skills self-document as `/migrate-bootstrap` and
> `/migrate-orchestrate`. Depending on your adev version the *registered* command may be namespaced
> (e.g. `/data-migration-migrate-orchestrate`). Run `adev extension list` and check your installed
> skills if a bare name isn't found.

---

## Repository layout

```
extensions/data-migration/      # the distributable extension (the product)
  adev-extension.yaml           #   manifest: provides {skills, domain-profile, governance, samples}
  bin/install-engine.sh         #   step-2 bootstrap: copies the engine into a consumer
  domain/                       #   migration domain profile (templates, gates, reviewers)
  skills/                       #   migrate-bootstrap, migrate-orchestrate (SKILL.md + helper)
  engine/                       #   generic state-machine engine + task-backend adapters
  contracts/                    #   migration-phases.yaml phase-contract template
  samples/                      #   golden reference phase contract
  README.md                     #   deep install + extension-point reference
.context-index/                 # this repo dogfoods adev to build the extension
fixtures/adev-migrations-eval/  # eval fixture: a legacy → dbt project used to dogfood end-to-end
```

---

## Developing this extension

This repo **dogfoods adev** to build the extension — the specs, plans, reviews, and validation under
`.context-index/specs/` drove the implementation.

```bash
pip install pyyaml
pytest -q          # full suite (engine + skills + packaging)
ruff check extensions/data-migration
```

The v1 build (all 13 chartered specs) is merged on `main`.
