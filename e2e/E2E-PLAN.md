# E2E Test Plan — `data-migration` extension (against the eval fixture)

End-to-end exercise of the **install → bootstrap → run** flow for the `data-migration` extension,
driven against the bundled `fixtures/adev-migrations-eval/` project (a legacy CSV pipeline → dbt).
Everything happens in an **isolated temp directory**; the repo and the committed fixture are never
mutated. The run is **idempotent** (Phase 0 cleans first) and **self-undoing** (Phase 9 tears down).

> **How to run it.** Execute one phase at a time and confirm the *Pass criteria* before moving on
> (the `⏸ STOP` markers). Each phase lists the exact commands and the expected result.

---

## Variables

```bash
EXT=/Users/dpavancini/Development/Indicium-RD/adev-migration-extension/extensions/data-migration
REPO=/Users/dpavancini/Development/Indicium-RD/adev-migration-extension
ROOT=/tmp/dm-e2e                 # the isolated sandbox (everything lives here)
CONSUMER=$ROOT/consumer          # the fixture copy = the "consumer" project
VENV=$ROOT/venv                  # isolated python env for the engine (PyYAML)
ADEV_PLUGIN="$HOME/.claude/plugins/cache/agentic-development/adev/0.27.7"
```

---

## Phase 0 — Cleanup (fresh start) + baseline capture

**Purpose:** guarantee a clean slate and record global state so teardown knows what to undo.

```bash
rm -rf "$ROOT"            # remove any sandbox from a prior run
mkdir -p "$ROOT"

# Record whether the two skills are ALREADY registered globally (so Phase 9 only
# removes them if THIS run introduced them). The install registers skills into the
# global adev plugin dir — the one non-isolated side effect.
ls -d "$ADEV_PLUGIN"/skills/data-migration-migrate-bootstrap \
      "$ADEV_PLUGIN"/skills/data-migration-migrate-orchestrate 2>/dev/null \
  | tee "$ROOT/.skills-preexisting" || true
```

- **Pass:** `$ROOT` is empty/new; `.skills-preexisting` written (may list 0, 1, or 2 paths).
- ⏸ **STOP** — confirm baseline captured.

---

## Phase 1 — Provision the isolated consumer (copy the fixture)

**Purpose:** stand up the consumer project from a clean copy of the fixture.

```bash
rsync -a --exclude '.git' --exclude '__pycache__' --exclude '.pytest_cache' \
         --exclude '.ruff_cache' "$REPO/fixtures/adev-migrations-eval/" "$CONSUMER/"
find "$CONSUMER" -maxdepth 1 | sort
test ! -d "$CONSUMER/.context-index" && echo "brownfield: no .context-index (expected)"
```

- **Expected:** `legacy/`, `dbt_project/`, `tests/`, `run_legacy.py`, … present; **no** `.context-index/`.
- **Pass:** consumer populated; no `.context-index/` (this is the brownfield case).
- ⏸ **STOP** — confirm consumer tree.

---

## Phase 2 — Initialize the consumer as an adev project (the prerequisite)

**Purpose:** both install steps require a pre-existing `.context-index/manifest.yaml`. In real use a
consumer runs **`/adev:init --brownfield`** from the project root. `/adev:init` is an interactive
skill rooted at the session's project, so for an automated/isolated run we use a **non-interactive
stand-in** that writes the minimal context `/adev:init` would produce.

**Canonical (documented) step — what a real user does:**

```text
cd $CONSUMER
/adev:init --brownfield      # scaffolds .context-index/ (manifest, constitution, governance dirs)
```

**Automation stand-in (this plan):** write a minimal `.context-index/manifest.yaml`:

```bash
mkdir -p "$CONSUMER/.context-index"
cat > "$CONSUMER/.context-index/manifest.yaml" <<'YAML'
project:
  name: "adev-migrations-eval-consumer"
  description: "E2E consumer: the adev-migrations-eval fixture."
  type: single-app
domain: data-migration
tasks:
  backend: json
completion:
  merge_policy: pr
YAML
```

- **Pass:** `$CONSUMER/.context-index/manifest.yaml` exists and parses.
- **Note for the report:** flag this as a stand-in for `/adev:init --brownfield`, not the real wizard.
- ⏸ **STOP** — confirm the consumer is now an adev project.

---

## Phase 3 — Install the extension surfaces (README step 1)

**Purpose:** deliver everything `adev extension install` carries through `provides.*`.

```bash
cd "$CONSUMER" && adev extension install "$EXT"
```

**Verify what landed in the consumer:**

```bash
cat "$CONSUMER/.context-index/domains/data-migration/domain.yaml"      # extends: data-engineering
ls   "$CONSUMER/.context-index/governance/"                            # review.yaml, validate.yaml
ls   "$CONSUMER/.context-index/samples/"                               # migration-phases.reference.md
grep -A3 installed_extensions "$CONSUMER/.context-index/manifest.yaml" # stamp present
adev extension list                                                    # data-migration registered
```

- **Expected:** domain profile installed (`extends: data-engineering`); governance merged (2 reviewers + parity gate); sample copied; manifest stamped.
- **Pass:** all four surfaces present; `adev extension list` shows `data-migration`.
- ⏸ **STOP** — confirm install report + the four surfaces.

---

## Phase 4 — Bootstrap the engine (README step 2) + idempotency

**Purpose:** deliver the half `provides.*` cannot — the engine, helper scripts, and contract.

```bash
bash "$EXT/bin/install-engine.sh" "$CONSUMER"        # prints a JSON summary
find "$CONSUMER/.context-index/scripts" -maxdepth 2 -type f | sort
# Idempotency: a second run must be a no-op diff.
before=$(find "$CONSUMER/.context-index/scripts" -type f -exec shasum {} \; | shasum)
bash "$EXT/bin/install-engine.sh" "$CONSUMER" >/dev/null
after=$(find "$CONSUMER/.context-index/scripts" -type f -exec shasum {} \; | shasum)
[ "$before" = "$after" ] && echo "IDEMPOTENT: re-run is a no-op" || echo "DRIFT on re-run"
```

- **Expected:** `scripts/engine/` (next_action.py, phase_ready.py, …, `backends/`), `scripts/skills/migrate-{bootstrap,orchestrate}/*.py`, `scripts/contracts/migration-phases.yaml`. JSON `{"status":"ok",...}` on stdout.
- **Pass:** payload present; second run is a no-op.
- ⏸ **STOP** — confirm engine payload + idempotency.

---

## Phase 5 — Verify the engine is runnable

**Purpose:** prove the installed engine executes in the consumer with its one dependency.

```bash
python3 -m venv "$VENV"
"$VENV/bin/pip" -q install pyyaml
"$VENV/bin/python" "$CONSUMER/.context-index/scripts/engine/next_action.py" --help
# Validate the shipped reference contract loads cleanly:
"$VENV/bin/python" "$CONSUMER/.context-index/scripts/engine/phase_contract.py" \
    "$CONSUMER/.context-index/scripts/contracts/migration-phases.yaml" 2>&1 | head
```

- **Expected:** `next_action.py --help` prints usage (exit 0); the reference contract validates.
- **Pass:** engine CLI runs; contract loads without a validation error.
- ⏸ **STOP** — confirm the engine runs in the consumer.

---

## Phase 6 — Author the phase contract for the fixture

**Purpose:** describe the fixture's real entities/phases so the skills have something to drive.

The fixture's dbt set is four `transformation_pipeline` entities — `stg_customers`, `stg_orders`,
`stg_products` (no upstreams) and `order_summary` (depends on the three `stg_*`). Start from the
shipped reference and trim/point the drivers at the fixture's tooling:

```bash
cp "$CONSUMER/.context-index/samples/migration-phases.reference.md" \
   "$CONSUMER/.context-index/scripts/contracts/migration-phases.yaml.src"
# Extract the YAML block → contracts/migration-phases.yaml, then edit:
#   - keep entity_type `transformation_pipeline`
#   - phases (e.g. MODEL → GENERATE → BUILD → TEST), each driver.kind: cli with a
#     `command` pointing at the fixture's tooling (dbt run/test, compare_outputs.py)
#   - a probe per phase (reached_when: exit_zero / stdout_json_true)
"$VENV/bin/python" "$CONSUMER/.context-index/scripts/engine/phase_contract.py" \
   "$CONSUMER/.context-index/scripts/contracts/migration-phases.yaml"   # must validate
```

- **Pass:** the authored contract validates (entity types, ordered phases, every `driver` resolvable, probes well-formed).
- **Caveat:** the **enumerate / lineage / artifact-generation / probe drivers are project-supplied.**
  For a deterministic run, reuse the fixture-target driver shape the extension's own tests use
  (`skills/migrate-bootstrap/tests/fixtures/eval_charter_config.py` — fake enumerate/lineage over the
  dbt tree) rather than authoring live dbt drivers.
- ⏸ **STOP** — confirm the contract validates; agree on driver wiring (live vs. fixture-shaped).

---

## Phase 7 — Run `migrate-bootstrap` (dry-run → real)

**Purpose:** enumerate → lineage → write inventory → register entities + `depends_on` edges.

```text
/migrate-bootstrap --charter <m> --dry-run    # preview the entity/edge set, register nothing
/migrate-bootstrap --charter <m>              # register for real
```

(Deterministic fallback for automation — drive the helper directly with the fixture's
enumerate/lineage drivers, exactly as the fixture-target test does, then assert via the engine:)

```bash
"$VENV/bin/python" "$CONSUMER/.context-index/scripts/engine/phase_ready.py" ...   # frontier
"$VENV/bin/python" "$CONSUMER/.context-index/scripts/engine/get_phase.py"  ...     # per-entity state
```

- **Expected:** 4 entities registered; exactly **3 `stg_* → order_summary` edges**; no dangling upstream; dropped/excluded entities reported, not silently dropped.
- **Pass:** entity + edge set matches the fixture topology; a re-run is idempotent (no duplicates).
- ⏸ **STOP** — confirm registered entities + edges.

---

## Phase 8 — Run `migrate-orchestrate` (dry-run → advance one entity)

**Purpose:** advance at least one entity one phase via a dispatched, engine-resolved driver.

```text
/migrate-orchestrate --dry-run             # print the readiness frontier + resolved drivers
/migrate-orchestrate --until <PHASE>       # advance entities up to a checkpoint phase
```

- **Expected:** the frontier shows the `stg_*` entities ready (no upstreams) and `order_summary`
  blocked until its `stg_*` upstreams reach the required phase; dispatching advances ≥1 entity one
  phase; `get_phase` reflects the new state; a re-run is a no-op (probe-before-dispatch).
- **Pass:** ≥1 entity advanced a phase; readiness gate held `order_summary` until upstreams ready;
  re-run idempotent.
- ⏸ **STOP** — confirm an entity advanced + the gate behaviour.

---

## Phase 9 — Teardown

**Purpose:** remove all sandbox state and undo the one global side effect (if this run caused it).

```bash
# 1. Remove the isolated sandbox (consumer + venv + everything).
rm -rf "$ROOT"

# 2. Undo global skill registration IFF this run introduced it (per Phase 0 baseline).
#    If .skills-preexisting listed both skills, they were already there — leave them.
#    Otherwise remove the dirs this run added + their hooks.json entries:
#      rm -rf "$ADEV_PLUGIN"/skills/data-migration-migrate-bootstrap
#      rm -rf "$ADEV_PLUGIN"/skills/data-migration-migrate-orchestrate
#      (and drop their entries from the provider hooks.json)
#    NOTE: $ROOT (incl. the baseline file) is gone after step 1 — capture the
#    baseline decision BEFORE removing $ROOT, or copy .skills-preexisting out first.
```

- **Pass:** `$ROOT` gone; global plugin skill state restored to the Phase 0 baseline; no other machine
  state changed.
- ⏸ **STOP** — confirm clean teardown.

---

## Pass / fail summary

| Phase | Checkpoint | Pass criteria |
|---|---|---|
| 0 | Cleanup + baseline | `$ROOT` fresh; skill baseline recorded |
| 1 | Provision consumer | fixture copied; no `.context-index/` |
| 2 | Init (stand-in) | `.context-index/manifest.yaml` present/valid |
| 3 | Install surfaces | domain + governance + sample + stamp; `extension list` shows it |
| 4 | Bootstrap engine | engine/helpers/contract under `scripts/`; idempotent re-run |
| 5 | Engine runs | `next_action.py --help` ok; reference contract validates |
| 6 | Phase contract | authored contract validates |
| 7 | migrate-bootstrap | 4 entities + 3 `stg_*→order_summary` edges; idempotent |
| 8 | migrate-orchestrate | ≥1 entity advanced; readiness gate held; idempotent |
| 9 | Teardown | sandbox gone; global state restored |

## Known caveats (call these out in the run report)

1. **Init is a stand-in.** Phase 2 writes a minimal manifest instead of running the interactive
   `/adev:init --brownfield`. Behaviour for the install/engine is equivalent; the wizard would also
   author a constitution + richer manifest.
2. **Drivers are project-supplied.** Phases 7–8 depend on enumerate/lineage/artifact/probe drivers.
   The deterministic path reuses the fixture-target driver shape from the extension's tests; a fully
   "live" run wires real dbt/compare-outputs drivers.
3. **One non-isolated side effect.** `adev extension install` registers the two skills into the global
   adev plugin dir. Phase 0 records whether they pre-existed; Phase 9 only removes what this run added.
