<!-- partial_schema: plan@1 -->

# Implementation Plan: Inventory read CLI (multi-verb query + --attr filter)

> **Methodology:** adev
> **Charter:** .context-index/specs/features/migration-inventory/charter.md
> **Spec:** .context-index/specs/features/migration-inventory/inventory-read-cli.spec.md
> **Review:** PASS_WITH_NOTES (2026-06-23)
> **Platform:** adev extension (Python 3.11+), stdlib-first, pytest

**Goal:** Build a thin multi-verb read CLI (`engine/bin/inventory_query.py`) over the existing `InventoryStore` + `InventoryGraph` + pluggable backend, exposing `ready`, `deps`, `upstream`, `downstream`, `blockers`, `requires`, `show`, `metrics`, and `lineage` as structured-JSON-on-stdout commands with a generic `--attr key=value` metadata filter, uniform `0`/`2` exit codes, and `--dry-run`.

**Architecture:** The CLI is a *pure view of disk truth* (constitution Principle 2): every invocation builds an `InventoryStore` (auto-import freshness check on `read()`), constructs an `InventoryGraph` from it, selects a `GraphBackend` (rustworkx-if-present else stdlib), and emits JSON. To keep the engine's "tests import the module directly, cwd=`engine/`" convention while honouring the spec's named entrypoint `engine/bin/inventory_query.py`, the **testable CLI logic lives in an importable module `engine/inventory/query_cli.py`** (`main`/`run`/`_build_parser`, mirroring `inventory/__main__.py` and `phase_ready.py`), and `engine/bin/inventory_query.py` is a **thin executable shim** that fixes `sys.path` and delegates to `inventory.query_cli.main`. Verb semantics map onto already-built primitives: `upstream`/`downstream`→`backend.upstream`/`downstream` (direct one-hop); `requires`→`backend.ancestors` (transitive upstream closure); `deps`→the entity record's declared `upstreams`; `blockers`→the id's direct upstreams that are not themselves topologically ready (unresolved subset); `ready`→`backend.ready` (purely topological); `metrics`→`backend.metrics` (pinned `{node_count, edge_count, ready_count, blocked_count}`). `--attr key=value` (repeatable, AND) filters candidate ids by `metadata[key] == value`, with the **key validated to `[a-zA-Z0-9_-]+`** and key/value **bound as SQLite parameters** in a dedicated store-level filter method (never string-concatenated into SQL/JSON-path). `lineage --format dot|json` emits a backend-neutral graph with **every node id/label escaped**. No new disk state; reads are idempotent.

> **Review notes carried forward (PASS_WITH_NOTES):**
> - `ready` is **topological** (all-upstreams-resolved), never phase-gated — reuse `backend.ready()` from `pluggable-graph-backend`, never the engine's phase-gated `compute_ready` (SA-1 BLOCKER, addressed in rev 2).
> - Inventory verbs emit only exit `0` (success/no-op incl. empty result) or `2` (fail-fast) — the engine's `1`/`3` codes never arise for reads (SA-4).
> - `--attr` key validated to `[a-zA-Z0-9_-]+`; key AND value **bound as SQLite parameters**, never concatenated into SQL or a JSON-path (SEC-4).
> - `lineage` DOT/JSON: all node ids/labels **escaped** so an id with quotes/newlines cannot break or inject (SEC-6).
> - `requires` is the **transitive upstream closure** verb, distinct from one-hop `upstream` and from declared `deps` (CON-5).
> - The three review approval gates (`EntityRecord.metadata`, rustworkx amendment, engine read-realignment) are **out of scope for this spec** — this CLI is a read-only view over the *already-landed* store/graph/backend; it adds no record field, no dependency, and does not touch the engine's frontier derivation.

---

## File Structure

**Create:**
- `extensions/data-migration/engine/inventory/query_cli.py` — the importable CLI: argv parsing (`_build_parser`), verb dispatch (`run`), JSON emitter, `main()` mapping named errors to exit codes. Owns all read-verb logic; testable in-process (`from inventory.query_cli import main, run`).
- `extensions/data-migration/engine/bin/inventory_query.py` — thin executable shim: inserts the engine dir on `sys.path` and delegates to `inventory.query_cli.main`. The spec's named entrypoint; carries no logic.
- `extensions/data-migration/engine/tests/test_inventory_query_cli.py` — unit tests for all verbs, `--attr` filter, error cases, exit codes, `--dry-run`, and `lineage` escaping (synthetic store; always run).
- `extensions/data-migration/engine/tests/test_inventory_query_attr_injection.py` — focused security tests: crafted `--attr` keys/values (quotes, `'`, `--`, JSON-path metacharacters, newlines) cannot inject; key charset validation; parameter binding.
- `extensions/data-migration/engine/tests/test_inventory_query_lineage_escaping.py` — focused tests: node ids/labels with quotes/newlines/backslashes do not break or inject into DOT or JSON output (both formats parse back / are well-formed).
- `extensions/data-migration/engine/tests/test_inventory_query_fixture_target.py` — fixture-target acceptance: run each verb against the `adev-migrations-eval` fixture entity set; SKIP-gated when the fixture submodule is absent (mirrors `test_inventory_graph_fixture_target.py`).

**Modify:**
- `extensions/data-migration/engine/inventory/errors.py` — add the `ENTITY_NOT_FOUND` named error-code constant (+ `__all__` entry); reuses `StoreError` (exit 2). `USAGE`/argv errors surface via argparse's own exit-2 path; `PATH_ESCAPE` and `DEPENDENCY_CYCLE` are reused (no new codes).
- `extensions/data-migration/engine/inventory/store.py` — add a read-only `filter_ids_by_metadata(pairs)` method that runs the `--attr` equality filter as a **parameterized** SQLite query over the derived index (key charset validated by the caller; key+value bound as parameters). Read-only — no write path touched. *(If a parameterized JSON-path query is impractical across SQLite builds, fall back to an in-Python equality filter over `read()` records — still never string-concatenating user input into SQL.)*
- `extensions/data-migration/engine/inventory/__init__.py` — re-export `ENTITY_NOT_FOUND` and the `query_cli` `main` for convenience (optional; keep surface minimal).

**Reference (read, do not modify):**
- `extensions/data-migration/engine/inventory/__main__.py` — the canonical inventory-CLI shape (argparse subcommands, `--project-root`/`--store-dir`/`--dry-run`, JSON-on-stdout, `main()` error mapping, no partial output on fault). Mirror this structure.
- `extensions/data-migration/engine/phase_ready.py` — engine read-only CLI conventions (argv flags, `run(args)`/`main(argv)` split, named-error→exit-code mapping, no `--dry-run` reasoning for read-only). Mirror the `run`/`main` separation for in-process testing.
- `extensions/data-migration/engine/inventory/graph.py` — `InventoryGraph`: `from_store`, `nodes()`, `edges()`, `has_node`, `entity_type`, `metadata`, `is_placeholder`, `build_summary`. Topology source; never re-derive.
- `extensions/data-migration/engine/inventory/backends/base.py` + `stdlib.py` + `factory.py` — `select_backend(graph)` and the core algorithm surface (`upstream`/`downstream`/`ancestors`/`descendants`/`ready`/`blocked`/`detect_cycle`/`metrics`). The CLI calls these; it never re-implements graph algorithms.
- `extensions/data-migration/engine/inventory/store.py` — `InventoryStore(read/import_jsonl)`, path-safety guards, `StoreRecord` fields (`id`/`entity_type`/`upstreams`/`metadata`). Reads flow through `store.read()`.
- `extensions/data-migration/engine/inventory/record.py` — `StoreRecord`, `validate_id` ( `[a-zA-Z0-9_-]+` grammar precedent for the `--attr` key charset).
- `extensions/data-migration/engine/inventory/errors.py` — `StoreError(code, message)` rendering + `bound_echo` + exit-code convention to mirror for `ENTITY_NOT_FOUND`.
- `extensions/data-migration/engine/tests/test_inventory_graph_fixture_target.py` — fixture-target pattern + canonical `adev-migrations-eval` entity set + skip-if-absent guard to mirror.
- `extensions/data-migration/engine/lifecycle_errors.py` — `DEPENDENCY_CYCLE` code reused by the transitive verbs.

---

## Context Packets

### Task 1 Context (`ENTITY_NOT_FOUND` error code)
- Spec: `inventory-read-cli.spec.md` (Error Cases — `ENTITY_NOT_FOUND` row; Behaviors — "verb targets a non-existent id")
- Charter: `migration-inventory/charter.md` (capability: Multi-verb read CLI)
- Source: `engine/inventory/errors.py` (full — mirror the named-constant + `StoreError` + `__all__` + exit-2 pattern)

### Task 2 Context (CLI scaffold: parser, dispatch, JSON emitter, `main`)
- Spec: `inventory-read-cli.spec.md` (Behavioral Contract — verb list, JSON stdout, exit `0`/`2`; Error Cases — unknown verb/flag, `--dry-run`)
- Source: `engine/inventory/__main__.py` (full — argparse subcommands, flags, `run`/`main`, error mapping, no partial output)
- Source: `engine/phase_ready.py` (full — `run(args)`/`main(argv)` split for in-process testing; read-only reasoning)
- Source: `engine/inventory/store.py` (signatures — `InventoryStore(__init__/read)`)
- Source: `engine/inventory/graph.py` (signatures — `InventoryGraph.from_store`, `nodes`, `edges`)
- Source: `engine/inventory/backends/factory.py` (signature — `select_backend(graph)`)

### Task 3 Context (read verbs: `ready`/`deps`/`upstream`/`downstream`/`requires`/`metrics`/`show`)
- Spec: `inventory-read-cli.spec.md` (Behavioral Contract — distinct verb semantics; Acceptance Criteria 1,3,4,5; Behaviors for each verb)
- Source: `engine/inventory/backends/base.py` (full — core method surface contract)
- Source: `engine/inventory/backends/stdlib.py` (full — exact `upstream`/`downstream`/`ancestors`/`ready`/`blocked`/`metrics` semantics the CLI maps onto)
- Source: `engine/inventory/graph.py` (`has_node`, `entity_type`, `metadata`, `is_placeholder` — for `show`)
- Source: `engine/inventory/store.py` (`read()` returns `StoreRecord` with declared `upstreams` — for `deps`)

### Task 4 Context (`blockers` verb — unresolved-upstream subset)
- Spec: `inventory-read-cli.spec.md` (Behavior — "blockers <id> emits the set of unsatisfied upstreams"; "blockers = subset of upstreams not yet resolved")
- Source: `engine/inventory/backends/stdlib.py` (`upstream`, `ready` — a direct upstream is "unresolved" iff it is not itself topologically ready)
- Source: `engine/inventory/backends/base.py` (signatures)

### Task 5 Context (`--attr key=value` metadata filter)
- Spec: `inventory-read-cli.spec.md` (Behavioral Contract + Behavior — key validated `[a-zA-Z0-9_-]+`, key/value bound as SQLite parameters, AND semantics; Error Cases — `--attr` value malformed)
- Source: `engine/inventory/record.py` (`validate_id` — the `[a-zA-Z0-9_-]+` charset precedent)
- Source: `engine/inventory/store.py` (full — where `filter_ids_by_metadata` lands; existing parameterized DB access via `db` module)
- Source: `engine/inventory/db.py` (signatures — how records/metadata are stored/queried; parameterized query precedent)

### Task 6 Context (`lineage --format dot|json` with full escaping)
- Spec: `inventory-read-cli.spec.md` (Behavioral Contract + Behavior — backend-neutral export, all ids/labels escaped against quote/newline break/injection; Acceptance Criterion 6)
- Source: `engine/inventory/graph.py` (`nodes()`, `edges()`, `entity_type`, `metadata` — the data to serialize)
- Charter: `migration-inventory/charter.md` (Out of Scope: renderers deferred — `lineage` emits a backend-neutral structure, NOT a rendered diagram)

### Task 7 Context (`bin/` executable shim)
- Spec: `inventory-read-cli.spec.md` (entrypoint named `engine/bin/inventory_query.py`)
- Source: `engine/inventory/__main__.py` (`if __name__ == "__main__": raise SystemExit(main())` precedent)
- Source: `engine/inventory/query_cli.py` (from Task 2 — `main` to delegate to)

### Task 8 Context (fixture-target acceptance)
- Spec: `inventory-read-cli.spec.md` (Acceptance Criterion 9 — each verb has a fixture-target check; Actionable Task Map — Fixture-target tests)
- Charter: `migration-inventory/charter.md` (Quality Attributes — Testability/fixture-target)
- Source: `engine/tests/test_inventory_graph_fixture_target.py` (full — `FIXTURE_ROOT`, skip-if-absent guard, canonical entity set to mirror)

## Parallelization

- Group A (sequential): Task 1 → Task 2 → Task 3 → Task 4 (shared file `query_cli.py`; Task 2 depends on Task 1's error code; Tasks 3-4 build verbs into the same module).
- Group B (sequential, depends on Task 2): Task 5 (`--attr`, touches `query_cli.py` + `store.py`).
- Group C (sequential, depends on Task 2): Task 6 (`lineage`, touches `query_cli.py`).
- Group D (depends on Task 2): Task 7 (`bin/` shim — small, independent file).
- Group E (depends on Tasks 2-6): Task 8 (fixture-target tests — read-only, new test file).

Because Groups A/B/C all write `query_cli.py`, they are best executed sequentially in number order to avoid edit conflicts. Task 7 (separate file) can run any time after Task 2.

## Task Summary

| # | Title | Complexity | Strategy | Depends On | Files |
|---|-------|-----------|----------|------------|-------|
| 1 | Add `ENTITY_NOT_FOUND` error code | small | unit | — | 0 create, 1 modify |
| 2 | CLI scaffold (parser, dispatch, JSON, `main`) | medium | unit | Task 1 | 2 create, 0 modify |
| 3 | Read verbs (`ready`/`deps`/`upstream`/`downstream`/`requires`/`metrics`/`show`) | medium | unit | Task 2 | 0 create, 1 modify |
| 4 | `blockers` verb (unresolved-upstream subset) | small | unit | Task 3 | 0 create, 1 modify |
| 5 | `--attr key=value` metadata filter (param-bound) | medium | unit | Task 2 | 1 create, 2 modify |
| 6 | `lineage --format dot\|json` with full escaping | medium | unit | Task 2 | 1 create, 1 modify |
| 7 | `engine/bin/inventory_query.py` executable shim | small | unit | Task 2 | 1 create, 0 modify |
| 8 | Fixture-target acceptance checks (all verbs) | medium | unit | Tasks 2-6 | 1 create, 0 modify |

---

## Task Structure

### Task 1: Add `ENTITY_NOT_FOUND` error code [specialist: none]

**Charter capability:** Multi-verb read CLI
**Strategy:** unit (source: fallback, confidence: high)
**Files:**
- Modify: `extensions/data-migration/engine/inventory/errors.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_query_cli.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_query_cli.py`

**Context to load:**
- `engine/inventory/errors.py` (mirror the named-constant + `StoreError` + `__all__` pattern)

- [ ] **Write failing test**

```python
def test_entity_not_found_code_exists_and_exits_2():
    from inventory.errors import ENTITY_NOT_FOUND, StoreError
    err = StoreError(ENTITY_NOT_FOUND, "table:absent")
    assert err.code == "ENTITY_NOT_FOUND"
    assert err.exit_code == 2
    assert "table:absent" in str(err)
```

- [ ] **Verify test fails**

Run: `python -m pytest tests/test_inventory_query_cli.py -q` (from `extensions/data-migration/engine`)
Expected: FAIL — `ImportError: cannot import name 'ENTITY_NOT_FOUND'`

- [ ] **Implement**

Add `ENTITY_NOT_FOUND = "ENTITY_NOT_FOUND"` to `errors.py` and append it to `__all__`. No new exit-code logic — `StoreError`'s default exit 2 applies.

- [ ] **Verify test passes**

Run: `python -m pytest tests/test_inventory_query_cli.py -q`
Expected: PASS

- [ ] **Commit**

Branch (if not already created): `feat/migration-inventory/inventory-read-cli`

```bash
git add extensions/data-migration/engine/inventory/errors.py extensions/data-migration/engine/tests/test_inventory_query_cli.py
git commit -m "feat(migration-inventory): add ENTITY_NOT_FOUND error code for read CLI"
```

---

### Task 2: CLI scaffold — parser, verb dispatch, JSON emitter, `main` [specialist: none]

**Charter capability:** Multi-verb read CLI
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 1
**Files:**
- Create: `extensions/data-migration/engine/inventory/query_cli.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_query_cli.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_query_cli.py`

**Context to load:**
- `engine/inventory/__main__.py` (canonical CLI shape to mirror)
- `engine/phase_ready.py` (`run`/`main` split for in-process testing)
- `engine/inventory/store.py`, `graph.py`, `backends/factory.py` (the objects `run` wires)

- [ ] **Write failing test**

```python
import json
import pytest

def test_unknown_verb_is_usage_error_exit_2(capsys):
    from inventory.query_cli import main
    code = main(["bogus", "--project-root", "."])
    assert code == 2  # argparse usage error

def test_metrics_emits_pinned_shape(tmp_path):
    # seed a 2-entity store, then:
    from inventory.query_cli import run, _build_parser
    args = _build_parser().parse_args(
        ["metrics", "--project-root", str(tmp_path), "--store-dir", "inventory"]
    )
    code = run(args)
    assert code == 0
```

- [ ] **Verify test fails**

Run: `python -m pytest tests/test_inventory_query_cli.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'inventory.query_cli'`

- [ ] **Implement**

Create `query_cli.py` mirroring `__main__.py`:
- `_build_parser()` — a subparser per verb (`ready`, `deps`, `upstream`, `downstream`, `blockers`, `requires`, `show`, `metrics`, `lineage`); positional `id` on the id-taking verbs; `--project-root` (default `.`), `--store-dir` (default `inventory`), `--dry-run` (store_true), repeatable `--attr` (`action="append"`), `--format` (choices `dot`/`json`, default `json`) on `lineage`. Argparse emits its own usage error + exit 2 for unknown verb/flag.
- `_build_graph(args)` helper — `store = InventoryStore(project_root, store_dir, dry_run=args.dry_run)`; `graph = InventoryGraph.from_store(store)`; `backend = select_backend(graph)`; return `(store, graph, backend)`.
- `run(args)` — dispatch table; verbs implemented in Tasks 3-6 (scaffold raises `NotImplementedError`-free placeholder returning empty results for `metrics` only in this task, or wire `metrics` here as the first real verb). Print `json.dumps(summary, sort_keys=True)`; return 0.
- `main(argv)` — parse, call `run`, catch `(StoreError, PathEscape, LifecycleError)` → print `CODE:message` to stderr, return `exc.exit_code`; no partial stdout on fault.

Wire `metrics` (→ `backend.metrics()`) as the first concrete verb so the scaffold is exercised end-to-end.

- [ ] **Verify test passes**

Run: `python -m pytest tests/test_inventory_query_cli.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/query_cli.py extensions/data-migration/engine/tests/test_inventory_query_cli.py
git commit -m "feat(migration-inventory): scaffold inventory_query CLI (parser, dispatch, metrics)"
```

---

### Task 3: Read verbs — `ready`/`deps`/`upstream`/`downstream`/`requires`/`show` [specialist: none]

**Charter capability:** Multi-verb read CLI
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Modify: `extensions/data-migration/engine/inventory/query_cli.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_query_cli.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_query_cli.py`

**Context to load:**
- `engine/inventory/backends/stdlib.py` (exact `upstream`/`downstream`/`ancestors`/`ready` semantics)
- `engine/inventory/graph.py` (`has_node`, `entity_type`, `metadata`, `is_placeholder` for `show`)
- `engine/inventory/store.py` (`read()` → `StoreRecord.upstreams` for `deps`)

- [ ] **Write failing test**

```python
def test_verbs_distinct_semantics(tmp_path):
    # store: c -> b -> a (c upstream b, b upstream a)
    from inventory.query_cli import run, _build_parser
    def q(*argv):
        args = _build_parser().parse_args([*argv, "--project-root", str(tmp_path)])
        # capture stdout JSON
        ...
    assert q("upstream", "table:c") == ["table:b"]          # one-hop
    assert q("requires", "table:c") == ["table:a", "table:b"]  # transitive
    assert q("deps", "table:c") == ["table:b"]              # declared edges
    assert q("ready") == ["table:a"]                         # topological
    # show returns record + node attrs incl. metadata
    rec = q("show", "table:c")
    assert rec["id"] == "table:c" and "metadata" in rec
```

- [ ] **Verify test fails**

Run: `python -m pytest tests/test_inventory_query_cli.py -q`
Expected: FAIL — verbs unimplemented (KeyError on dispatch / empty results)

- [ ] **Implement**

In `run`, implement each verb. For id-taking verbs, **probe existence first**: `if not graph.has_node(id): raise StoreError(ENTITY_NOT_FOUND, id)`. Then:
- `ready` → `{"ready": backend.ready()}`
- `upstream`/`downstream` → `{"upstream"/"downstream": backend.upstream(id)/downstream(id)}`
- `requires` → `{"requires": backend.ancestors(id)}` (transitive upstream closure)
- `deps` → declared upstreams from the entity's `StoreRecord` (look up the record via `store.read()`); emit `{"deps": sorted(record.upstreams)}`
- `show` → `{"id":..., "entity_type":..., "upstreams":..., "metadata":..., "placeholder": graph.is_placeholder(id)}`

Wrap transitive verbs (`requires`) so a `DEPENDENCY_CYCLE` from the backend surfaces as exit 2.

- [ ] **Verify test passes**

Run: `python -m pytest tests/test_inventory_query_cli.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/query_cli.py extensions/data-migration/engine/tests/test_inventory_query_cli.py
git commit -m "feat(migration-inventory): implement ready/deps/upstream/downstream/requires/show verbs"
```

---

### Task 4: `blockers` verb — unresolved-upstream subset [specialist: none]

**Charter capability:** Multi-verb read CLI
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 3
**Files:**
- Modify: `extensions/data-migration/engine/inventory/query_cli.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_query_cli.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_query_cli.py`

**Context to load:**
- `engine/inventory/backends/stdlib.py` (`upstream`, `ready` — define "unresolved" topologically)

- [ ] **Write failing test**

```python
def test_blockers_are_unresolved_upstreams(tmp_path):
    # c -> b -> a : b is blocked by a (a is ready/resolved root)
    from inventory.query_cli import run, _build_parser
    # blockers(c) = direct upstreams of c that are not themselves ready
    assert q("blockers", "table:c") == ["table:b"]   # b not ready (it has upstream a)
    assert q("blockers", "table:b") == []            # a is ready -> not a blocker
```

- [ ] **Verify test fails**

Run: `python -m pytest tests/test_inventory_query_cli.py -q`
Expected: FAIL — `blockers` unimplemented / returns wrong set

- [ ] **Implement**

`blockers(id)`: probe existence (`ENTITY_NOT_FOUND`), compute `ready_set = set(backend.ready())`, return `{"blockers": [u for u in backend.upstream(id) if u not in ready_set]}` (sorted). A direct upstream is a blocker iff it is not itself topologically ready (its own upstreams unresolved). Document this topological definition in the docstring (no phase/lifecycle state — Principle 2).

- [ ] **Verify test passes**

Run: `python -m pytest tests/test_inventory_query_cli.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/query_cli.py extensions/data-migration/engine/tests/test_inventory_query_cli.py
git commit -m "feat(migration-inventory): implement blockers verb (unresolved-upstream subset)"
```

---

### Task 5: `--attr key=value` metadata filter (parameter-bound) [specialist: none]

**Charter capability:** Multi-verb read CLI
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Create: `extensions/data-migration/engine/tests/test_inventory_query_attr_injection.py`
- Modify: `extensions/data-migration/engine/inventory/query_cli.py`
- Modify: `extensions/data-migration/engine/inventory/store.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_query_attr_injection.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_query_attr_injection.py`

**Context to load:**
- `engine/inventory/record.py` (`validate_id` — the `[a-zA-Z0-9_-]+` charset precedent)
- `engine/inventory/store.py` + `db.py` (parameterized SQLite query precedent)

- [ ] **Write failing test**

```python
def test_attr_filters_by_metadata_equality_AND(tmp_path):
    # entities: a{country=BR,tier=1}, b{country=BR,tier=2}, c{country=US,tier=1}
    assert set(q("ready", "--attr", "country=BR")) == {"table:a", "table:b"}  # if both ready
    assert set(q("ready", "--attr", "country=BR", "--attr", "tier=1")) == {"table:a"}  # AND

def test_attr_key_charset_validated():
    code = main(["ready", "--attr", "bad key=v", "--project-root", "."])
    assert code == 2  # key not [a-zA-Z0-9_-]+

def test_attr_missing_equals_is_usage_error():
    code = main(["ready", "--attr", "noequals", "--project-root", "."])
    assert code == 2

def test_attr_value_cannot_inject():
    # crafted value with quotes / -- / JSON-path metachars returns no rows, never errors-by-injection
    assert q("ready", "--attr", "country=' OR 1=1 --") == []
```

- [ ] **Verify test fails**

Run: `python -m pytest tests/test_inventory_query_attr_injection.py -q`
Expected: FAIL — `--attr` not parsed / `filter_ids_by_metadata` missing

- [ ] **Implement**

1. In `query_cli.py`: parse each `--attr` token, splitting on the **first** `=`; a token without `=` → usage error (exit 2, naming the bad token). Validate the key against `re.compile(r"^[a-zA-Z0-9_-]+$")` — non-match → usage error (exit 2). Collect `[(key, value), ...]`.
2. Add `InventoryStore.filter_ids_by_metadata(pairs)` — a read-only method returning the set of ids whose `metadata[key] == value` for every pair. Implement as a **parameterized** SQLite query (`json_extract(metadata, '$.' || ?, ...)` style with the key/value **bound as parameters**, never concatenated) OR, if portable JSON-path binding is impractical, an in-Python equality filter over `read()` records (still no string interpolation of user input). The key charset is pre-validated by the caller.
3. Apply the filter to the candidate id set of the active verb (intersect with `ready`/`upstream`/etc. output) before emitting.

- [ ] **Verify test passes**

Run: `python -m pytest tests/test_inventory_query_attr_injection.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/query_cli.py extensions/data-migration/engine/inventory/store.py extensions/data-migration/engine/tests/test_inventory_query_attr_injection.py
git commit -m "feat(migration-inventory): add parameter-bound --attr metadata filter"
```

---

### Task 6: `lineage --format dot|json` with full escaping [specialist: none]

**Charter capability:** Multi-verb read CLI
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Create: `extensions/data-migration/engine/tests/test_inventory_query_lineage_escaping.py`
- Modify: `extensions/data-migration/engine/inventory/query_cli.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_query_lineage_escaping.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_query_lineage_escaping.py`

**Context to load:**
- `engine/inventory/graph.py` (`nodes()`, `edges()`, `entity_type`, `metadata`)
- `migration-inventory/charter.md` (renderers deferred — `lineage` is a backend-neutral structure, not a rendered diagram)

- [ ] **Write failing test**

```python
import json

def test_lineage_json_is_valid_and_complete(tmp_path):
    out = q_raw("lineage", "--format", "json")     # captured stdout
    doc = json.loads(out)
    assert "nodes" in doc and "edges" in doc

def test_lineage_dot_escapes_quotes_and_newlines(tmp_path):
    # seed an id containing a double-quote and a newline (if the id grammar allows; else a label)
    out = q_raw("lineage", "--format", "dot")
    # no raw unescaped quote breaks a node statement; output is single well-formed digraph
    assert out.count("digraph") == 1
    # the crafted metachar appears only in escaped form
    assert '"\\""' in out or '\\"' in out
```

- [ ] **Verify test fails**

Run: `python -m pytest tests/test_inventory_query_lineage_escaping.py -q`
Expected: FAIL — `lineage` unimplemented

- [ ] **Implement**

`lineage(format)`:
- Build `nodes = [{"id":..., "entity_type":..., "metadata":..., "placeholder":...}]` and `edges = [{"from": d, "to": u}]` from the graph (sorted for determinism).
- `--format json` → `json.dumps({"nodes": nodes, "edges": edges}, sort_keys=True)` (JSON escaping is inherent — verifies it parses back).
- `--format dot` → emit a `digraph` with **every id/label escaped**: define `_dot_escape(s)` that backslash-escapes `"` and `\\` and replaces newlines with `\\n` so an id containing quotes/newlines cannot terminate a node statement or inject a new one. Wrap every id in double quotes.
- Note: the id grammar (`validate_id`) already forbids control chars in real ids; the escaping is defense-in-depth and also covers labels/metadata-derived strings. Test against synthetic ids/labels carrying the metachars.

- [ ] **Verify test passes**

Run: `python -m pytest tests/test_inventory_query_lineage_escaping.py -q`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/inventory/query_cli.py extensions/data-migration/engine/tests/test_inventory_query_lineage_escaping.py
git commit -m "feat(migration-inventory): implement lineage dot/json export with full escaping"
```

---

### Task 7: `engine/bin/inventory_query.py` executable shim [specialist: none]

**Charter capability:** Multi-verb read CLI
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2
**Files:**
- Create: `extensions/data-migration/engine/bin/inventory_query.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_query_cli.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_query_cli.py`

**Context to load:**
- `engine/inventory/__main__.py` (`raise SystemExit(main())` precedent)
- `engine/inventory/query_cli.py` (the `main` to delegate to)

- [ ] **Write failing test**

```python
import subprocess, sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]

def test_bin_shim_runs_metrics(tmp_path):
    # seed a store under tmp_path/inventory, then invoke the shim as a subprocess
    proc = subprocess.run(
        [sys.executable, str(ENGINE / "bin" / "inventory_query.py"),
         "metrics", "--project-root", str(tmp_path), "--store-dir", "inventory"],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0
    assert "node_count" in proc.stdout
```

- [ ] **Verify test fails**

Run: `python -m pytest tests/test_inventory_query_cli.py -q -k bin_shim`
Expected: FAIL — `bin/inventory_query.py` does not exist

- [ ] **Implement**

Create `bin/inventory_query.py`:
```python
#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # engine dir
from inventory.query_cli import main
if __name__ == "__main__":
    raise SystemExit(main())
```
Mark executable. The shim carries no logic — all behavior lives in `query_cli.main`.

- [ ] **Verify test passes**

Run: `python -m pytest tests/test_inventory_query_cli.py -q -k bin_shim`
Expected: PASS

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/bin/inventory_query.py extensions/data-migration/engine/tests/test_inventory_query_cli.py
git commit -m "feat(migration-inventory): add inventory_query bin shim entrypoint"
```

---

### Task 8: Fixture-target acceptance checks (all verbs) [specialist: none]

**Charter capability:** Multi-verb read CLI
**Strategy:** unit (source: fallback, confidence: high)
**Depends on:** Task 2, Task 3, Task 4, Task 5, Task 6
**Files:**
- Create: `extensions/data-migration/engine/tests/test_inventory_query_fixture_target.py`
- Test: `extensions/data-migration/engine/tests/test_inventory_query_fixture_target.py`

**Tests:** `extensions/data-migration/engine/tests/test_inventory_query_fixture_target.py`

**Context to load:**
- `engine/tests/test_inventory_graph_fixture_target.py` (`FIXTURE_ROOT`, skip-if-absent guard, canonical entity set to mirror)
- `migration-inventory/charter.md` (Quality Attributes — Testability/fixture-target: ≥1 acceptance check per spec runs the CLI against `adev-migrations-eval`)

- [ ] **Write failing test**

```python
import pytest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
FIXTURE_ROOT = REPO_ROOT / "fixtures" / "adev-migrations-eval"

pytestmark = pytest.mark.skipif(
    not FIXTURE_ROOT.exists(),
    reason="adev-migrations-eval fixture submodule not checked out",
)

def test_every_verb_runs_against_eval_fixture(tmp_path):
    # materialize the fixture's canonical entities into a store under tmp_path, then
    # exercise ready/deps/upstream/downstream/blockers/requires/show/metrics/lineage,
    # asserting exit 0 and well-formed JSON for each.
    ...
```

- [ ] **Verify test fails**

Run: `python -m pytest tests/test_inventory_query_fixture_target.py -q`
Expected: FAIL (or SKIP if fixture absent) — assertions unmet until verbs land

- [ ] **Implement**

Mirror `test_inventory_graph_fixture_target.py`: load the fixture's canonical entity set into a `tmp_path` store (write JSONL, let `read()` import), then run each verb via `inventory.query_cli.run`/`main`, asserting exit 0 and JSON-parseable stdout. Pick one entity with known upstreams to assert `requires`/`deps`/`blockers` correctness against the fixture topology. SKIP-gated when the fixture submodule is absent.

- [ ] **Verify test passes**

Run: `python -m pytest tests/test_inventory_query_fixture_target.py -q`
Expected: PASS (or SKIP when the fixture is not checked out)

- [ ] **Commit**

```bash
git add extensions/data-migration/engine/tests/test_inventory_query_fixture_target.py
git commit -m "test(migration-inventory): fixture-target acceptance for all inventory_query verbs"
```

---

## Quality Gates

After all tasks are complete, `/adev:validate` verifies the full quality gate suite. Results are recorded in the validation report (`.validate.md`), not in this plan.

- Tests pass: `pytest -q` (run from `extensions/data-migration/engine`, the engine's `sys.path` root)
- Lint passes: `ruff check .`
- All acceptance criteria from the spec satisfied:
  - `ready` JSON array (topological) — Task 3
  - `--attr key=value` equality filter, repeatable AND — Task 5
  - `show <id>` record + node attrs incl. `metadata` — Task 3
  - `deps`/`upstream`/`downstream`/`blockers`/`requires` correct sets — Tasks 3, 4
  - `metrics` aggregate counts — Task 2
  - `lineage --format dot|json` valid backend-neutral graph — Task 6
  - unknown verb/flag → exit 2; missing id → `ENTITY_NOT_FOUND` exit 2 — Tasks 1, 2, 3
  - `--dry-run` no writes — Tasks 2 (reads are inherently read-only)
  - each verb has a fixture-target acceptance check — Task 8
- Security gates: `--attr` key charset + parameter binding (no injection) — Task 5; `lineage` id/label escaping — Task 6; store-path containment inherited from `InventoryStore` (`PATH_ESCAPE`).
