# data-migration — a reusable adev extension for data-pipeline migrations

`data-migration` packages two orchestration skills — **`migrate-bootstrap`**
(a set-level charter scaffolder) and **`migrate-orchestrate`** (a
state-machine-driven migration coordinator) — together with a generic
state-machine **engine** and a **phase-contract** template. Install it into any
data-pipeline migration project, supply a handful of project-specific drivers,
and drive entities through their migration phases.

The extension is **vendor-neutral**: source system, source tech, cloud, target
framework, and task backend are all extension points behind documented
interfaces. The core resolves drivers through one map; it never implements them.

---

## Two-step install contract

Installing this extension is **two steps**, because adev's install machinery has
no channel for arbitrary script payloads. The two steps deliver disjoint halves
of the extension, and **both are required** for a runnable migration capability.

> **Prerequisite — the consumer must already be an adev project.** Both steps
> require an existing `.context-index/manifest.yaml`; neither creates it. `adev
> extension install` stamps that manifest (it errors with `ENOENT` if it's
> missing), and `install-engine.sh` exits `NO_CONTEXT_INDEX` without it. If the
> project isn't on adev yet, run `/adev:init` (`--brownfield` over existing code)
> **before** step 1.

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
- the skills' **helper scripts** (`migrate-bootstrap/bootstrap.py`,
  `migrate-orchestrate/orchestrate.py`);
- the **phase-contract template** (`contracts/migration-phases.yaml`).

Resulting layout in the consumer:

```
<consumer-root>/.context-index/scripts/
├── engine/                       # the runnable state-machine engine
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

## Configuring your own reviewers and validation checks

The extension installs **read-only** governance through `provides.governance` — two
spec reviewers (`migration-contract-reviewer`, `cross-spec-seam-reviewer`) and a
parity quality-gate (`migration-parity`). Your project **layers its own on top**:
adev merges governance **by `id`**, so the extension's entries and yours coexist
(on an `id` collision your project wins; the extension only fills gaps).

Governance lives in the consumer's `.context-index/governance/`:

| File | Holds | Run by |
|---|---|---|
| `review.yaml` | spec **reviewers** (LLM; read specs, emit findings) | `/adev:review-specs` |
| `validate.yaml` | post-implementation **validation checks** | `/adev:validate` |
| `gates.yaml` | **quality-gate commands** (Check 1 — your test/lint runners) | `/adev:validate` Check 1 |

### Add a reviewer

Append an entry under `reviewers:` in `.context-index/governance/review.yaml`:

```yaml
reviewers:
  - id: parity-contract-reviewer        # unique id (≤128 chars); collision → project wins
    name: "Parity Contract Reviewer"
    dispatch: always                     # always | on-demand
    profile: read-only                   # read-only LLM reviewer — no shell, no network
    severity_cap: blocker                # blocker | error | warning | advisory (caps findings)
    context_pack: base
    prompt: "Review this migration spec: confirm the target model's columns and grain
      match the source, that every source→target column mapping is declared, and that
      row-count / aggregate parity assertions exist. Missing parity coverage is a blocker."
```

### Add a validation check

Append under `validators:` in `.context-index/governance/validate.yaml`. Two kinds:

```yaml
validators:
  # (a) A command gate — runs your own runner and fails on non-zero exit.
  - id: row-count-parity
    kind: quality-gate
    profile: read-only
    command: ["pytest", "-q", "tests/parity"]   # ARGV LIST — never a shell string
    severity: error                              # error fails validation; warning is advisory
    description: "Source vs. migrated-target row-count + aggregate parity."

  # (b) An LLM check — a reviewer-style judgement at validate time.
  - id: no-silent-drops
    kind: subagent-review
    profile: read-only
    severity: error
    prompt: "Confirm the implementation records every blocked / excluded / deferred
      entity (blocker record, label, or summary field) and never silently truncates."
```

For the project's **main test/lint gates** (Check 1), add to `.context-index/governance/gates.yaml`:

```yaml
gates:
  - id: parity-suite
    description: "Run the migration parity suite"
    command: ["pytest", "-q"]            # ARGV LIST
    severity: error
    tier: fast                           # fast | integration | e2e
```

### Rules that matter (enforced by the installer's merge schema)

- **Unique `id`** per entry. Reuse an existing/extension `id` to *override* it (your values win,
  field-by-field); use a new `id` to *add* alongside.
- **Flat values only** — every field is a scalar or an array-of-strings; **no nested objects**.
- **Commands are argv arrays** (`["pytest","-q"]`), **never** a shell string (`"pytest -q"`). A string
  form is rejected (`QUALITY_GATE_COMMAND_SHELL`) — this is the shell-injection guard.
- **Credentials by name only** — reference env-var *names* in a prompt/command, never an inlined value.
- **Severities:** a reviewer/validator finding stamped `blocker` (≥ `blocker_threshold`, default 1)
  blocks; `error` fails validation; `warning`/`advisory` are informational.

> **Severity-stamping prerequisite.** For findings to carry their real severity (rather than
> defaulting to `warning`), the active **domain must resolve** — set `domain:` in
> `.context-index/manifest.yaml` and keep `.context-index/governance/` present. With no domain/governance
> resolvable, adev logs `DOMAIN_CONFIG_DEGRADED` and defaults every finding to `warning`.

You can also ship a *new* migration domain profile (with its own bundled `reviewers.yaml` /
`gates.yaml` defaults) by authoring one under a `domain/` dir and wiring it through your own
extension's `provides.domain-profile` — see this extension's `domain/` for the shape.

---

## Worked example — install + bootstrap + run against the eval fixture

The repo ships an evaluation fixture at `fixtures/adev-migrations-eval/` — a
small legacy → dbt migration project used to dogfood the extension end to end.

```bash
# 0. Start from a copy of the fixture (never mutate the committed tree).
cp -R fixtures/adev-migrations-eval /tmp/eval-consumer
cd /tmp/eval-consumer

# 1. Initialize adev over the consumer FIRST — the fixture is not yet an adev
#    project. Both install steps below REQUIRE a pre-existing
#    .context-index/manifest.yaml and neither creates it: `adev extension install`
#    errors with ENOENT on the missing manifest, and install-engine.sh exits
#    NO_CONTEXT_INDEX. Run the /adev:init skill with --brownfield from this
#    directory to scaffold .context-index/ without disturbing the code.

# 2. Install the extension's provides.* surfaces (skills + domain + governance +
#    samples). This STAMPS the manifest created in step 1 — it does not create
#    .context-index/.
adev extension install <path-to>/extensions/data-migration

# 3. Bootstrap the engine + helper scripts + phase-contract template.
bash <path-to>/extensions/data-migration/bin/install-engine.sh /tmp/eval-consumer

# The engine is now runnable from the consumer's scripts dir:
python /tmp/eval-consumer/.context-index/scripts/engine/next_action.py --help

# 4. Adapt contracts/migration-phases.yaml to your entities + drivers, then
#    drive the migration with the installed skills:
#      /migrate-bootstrap     # enumerate → lineage → inventory → register entities
#      /migrate-orchestrate   # walk each entity through its phases (probe → dispatch)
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
