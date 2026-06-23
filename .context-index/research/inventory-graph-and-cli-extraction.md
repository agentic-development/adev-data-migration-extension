---
topic: "Extracting the inventory graph + inventory CLI into the data-migration extension as a modular, extensible capability"
date: "2026-06-23"
relates-to: ""
sources:
  - internal
status: draft
---

## Summary

A reference data-pipeline migration project ships a mature, well-tested **inventory
library** — a NetworkX-backed graph over migration entities plus a multi-verb query CLI
and a sync CLI — that the migration orchestration depends on for readiness frontiers,
blocker root-cause chains, suitability scoring, and graph rendering. This extension
already has the *seams* for it (an `EntitySource`/`EntityRegistrar` backend abstraction, a
stdlib `dependency_graph.py`, a `bootstrap.write_inventory` that emits flat records) but
**no graph object, no query CLI, and no renderers**. The recommended path is to port the
graph + query layers as a new `engine/inventory/` package, rebuilt on the extension's
existing stdlib idioms (no NetworkX, no PyYAML beyond the approved exception) and on the
backend-role interfaces, while leaving every source-system probe, schema pin, and phase
map as injected extension points. The source's biggest design wins (the typed-node
chokepoint, source-precedence resolution, the closed blocker-reason enum, deterministic
suitability scoring) are all source-agnostic and transfer directly; its biggest liabilities
for a generic extension (a hardcoded source-catalog schema, a cloud-specific existence
probe, a fixed phase/skill map) must be pushed behind interfaces.

## Findings

### Internal — the reference implementation (source project)

The library lives at `…/.context-index/scripts/src/ambev_inventory/` (~11,800 LOC across
the package + `bin/` CLIs). It is structured as independently-shipped "capabilities". The
parts relevant to "inventory graph + inventory CLI" are:

**1. The graph core — `inventory_graph.py` (2,513 LOC), class `InventoryGraph`.**
A lazy-loading, mtime/content-oid-cached, NetworkX `DiGraph` view over migration entities.
Key design elements, all source-agnostic and worth porting:

- **Typed-node chokepoint (`_add_typed_node`).** The single method allowed to add a node;
  it validates `node_type ∈ NODE_TYPES` (a closed 4-value enum: `entity`, `phase_event`,
  `beads_epic`, `beads_issue`). A grep test forbids any direct `add_node` elsewhere. This
  is the structural enforcement of an anti-collision rule (task-tracker ancestor types may
  never become graph nodes — they live in entity attributes). This pattern maps cleanly
  onto the extension's constitution Principle 3 (closed taxonomy, no vendor leakage).
- **Two load paths feeding one cache:** per-entity-YAML glob (`_build_from_yamls`) and a
  single JSONL store (`from_store` / `_build_from_store`), both calling a shared
  `_emit_topology_edges` so topology is identical regardless of source ("parity contract").
  Cache is JSON `node_link_data` (never pickle — explicit security note).
- **Source precedence resolution.** `SOURCE_PRECEDENCE = ("operator","deployed","lineage","ado")`
  with a per-field "winner" recorded. `EntityRecord` carries `sources` (raw per-source dicts)
  and `resolved` (precedence-applied). This is the heart of reconciling conflicting truth
  (hand-authored override vs. live-probe vs. local-code lineage vs. central catalog).
- **Placeholder nodes (ADR-0006).** A declared upstream with no record is added through the
  chokepoint as `placeholder=True` *before* `add_edge`, so an implicit auto-vivified node
  can never bypass the type guard. Dangling upstreams are surfaced, never dropped.
- **Self-edge and spurious-cycle defenses.** `_break_spurious_dependency_cycles`, plus
  self-reference drops at both the lineage-parse layer and the edge-emit layer.
- **Query surface (≈40 public methods):** `upstream`/`downstream`/`ancestors`/`descendants`,
  `requires`/`blockers`/`ready` (the readiness frontier), `next_dispatchable`,
  `blocked_root_cause` (ordered nearest→farthest chain with cycle detection),
  `is_migrated` (canonical `MigrationVerdict`), `suitability_score` + `score_components`
  (deterministic [0,1] ranking from four named, auditable components: class / no_blockers /
  leaf / resolved_meta), `metrics`/`metrics_aggregate`, and renderers `to_mermaid` /
  `to_dot` / `to_d3_json` with a render-budget guard (`RenderTooLarge`).

**2. The lineage parser — `graph_extractor.py` (487 LOC).** A pure, dependency-free CSV
parser that turns a lineage-tracer CSV into a `LineageGraph` (tables produced/read,
upstream pipelines, external platforms, notebooks). Notable generic machinery:
`parse_upstream_pipeline_cell` with paren-aware top-level-semicolon splitting, a closed
skip-substring list for external platforms, connector-direction-verb and credential-token
drops (so secrets/`read`/`write` never form phantom edges), `clean_path` canonicalization
(`[PARAM:x]` → `__PARAM__`, NFC, lowercase), and `is_self_reference` normalization. The
*mechanics* are reusable; the *column schema* (`_REQUIRED_COLUMNS`, the `source_type` enum
regex) is project-specific and must be made injectable.

**3. The types — `types.py` (273 LOC).** Frozen dataclasses for every return shape
(`EntityRecord`, `PhaseEvent`, `NextWork`, `ChainStep`/`ChainResult`, `MigrationVerdict`,
`Prereq`, `Blocker`) plus the closed enums. Contains two project-coupled tables that must
become config: `TERMINAL_PHASES` (per-entity-type terminal phases) and
`DEFAULT_NEXT_PHASE_MAP` / `DEFAULT_SKILL_MAP` (hardcoded phase ordering + skill names).

**4. The query CLI — `bin/inventory_query.py` (1,372 LOC).** `argparse` sub-verbs:
`is-migrated`, `deps`, `upstream`, `downstream`, `ready` (with rich candidate-selection
filters: `--migration-class`/`--exclude-class`/`--country`/`--source-repo`/`--scaffolded`/
`--has-epic`, plus `--rank`/`--top`/`--counts`/`--by`), `blockers`, `produces`, `reads`,
`consumers`, `requires`, `status`, `metrics`, `show`, `lineage` (dot|json), `refresh`. It is
a thin shell over `InventoryGraph`. The `--country`/`--source-repo` filters and `refresh`
fetch/publish plumbing are project-specific; the verb structure is generic.

**5. The sync CLI — `bin/inventory_sync.py` (1,939 LOC) + `central_schema.py` (218) +
`iris_probe.py` (168).** This is the **most project-coupled** layer: it connects to a
specific cloud data warehouse, reads a pinned central-catalog schema (versioned table/column
manifests with dated drift notes), and runs a cloud-cluster filesystem existence probe.
**This should NOT be ported as-is** — it is the concrete realization of what the extension
calls a "phase probe / source enumeration extension point." Only its *role* (produce/refresh
the inventory store, probe whether an entity is deployed) belongs in the generic layer; the
implementation is a consumer-supplied driver.

**6. Task-tracker glue — `_beads.py` (155 LOC).** A thin `br`-CLI wrapper for the
`load_beads_overlay` (epic/issue overlay). The extension already has its own backend
abstraction (`engine/backends/`) with a beads adapter, so this overlay should route through
the existing `StatusSink`/`EntityRegistrar` roles rather than re-vendoring a beads client.

**Dependencies:** the source library hard-depends on **NetworkX** (`import networkx as nx`,
used only in `inventory_graph.py`) and PyYAML.

### Internal — the target extension (what already exists)

- **`engine/dependency_graph.py` (387 LOC)** already implements the overlapping subset in
  **pure stdlib**: `derive_edges`, an iterative-DFS `detect_cycle` (`DEPENDENCY_CYCLE`,
  bounded member list, no recursion ceiling), an ordered-phase comparator from the phase
  contract's `phases[].index`, `compute_ready` / `compute_blocked` / `compute_backlog`, and
  an `ENTITY_SET_TOO_LARGE` guard. It reads entities through the `EntitySource` role and
  recomputes from disk every call (idempotency). This is the existing analogue of the
  source's `ready`/`blockers` and is the natural base to *extend*, not duplicate.
- **`engine/backends/roles.py` + `types.py`** define the role interfaces (`EntitySource`,
  `StatusSink`, `EntityRegistrar`, aggregate `BackendAdapter`) and the canonical
  `EntityRecord{id, entity_type, upstreams, …}` + frozen `DependencyEdge{from_, to}` with a
  strict `<entity_type>:<slug>` id grammar. Any ported graph must consume *these* records,
  not the source's richer `EntityRecord`.
- **`skills/migrate-bootstrap/bootstrap.py`** is the enumerate→lineage→inventory→register
  pipeline, but its `write_inventory` emits a flat `[{id, entity_type, upstreams}]` list —
  **no graph, no precedence, no conflict resolution, no renderers**. Enumerate and lineage
  are injected callables (delegation-only). This is exactly where a richer inventory artifact
  + graph would slot in.
- **`engine/pyproject.toml`** declares the engine **stdlib-first**, with PyYAML as the single
  operator-approved dependency exception. NetworkX is *not* present and would require human
  approval to add.
- **`contracts/migration-phases.yaml`** is the contract that already externalizes the
  per-entity-type phase enums + driver bindings — i.e. the generic replacement for the
  source's hardcoded `TERMINAL_PHASES` / `DEFAULT_NEXT_PHASE_MAP` / `DEFAULT_SKILL_MAP`.

### Internal — gap analysis (source capability vs. extension)

| Capability | Source project | This extension today |
|---|---|---|
| Edge derivation + cycle detect | NetworkX + custom | `dependency_graph.py` (stdlib) ✅ |
| Readiness frontier (`ready`) | `InventoryGraph.ready` (+ filters) | `compute_ready` (no filters) ⚠ partial |
| Blocked partition / reasons | `blockers`, `blocked_root_cause` chain | `compute_blocked` (flat reasons) ⚠ partial |
| Source-precedence resolution | `SOURCE_PRECEDENCE`, `resolved` view | ✗ absent |
| Conflict detection | `conflicts.py` + CLI | ✗ absent |
| Suitability scoring / ranking | `suitability_score`, `score_components` | ✗ absent |
| Migration verdict (`is_migrated`) | `MigrationVerdict` + probe precedence | ✗ absent |
| Graph renderers (mermaid/dot/d3) | `to_mermaid`/`to_dot`/`to_d3_json` | ✗ absent |
| Query CLI (multi-verb) | `inventory_query.py` | ✗ absent |
| Source enumeration / probe | `inventory_sync.py` + `iris_probe` | injected driver seam only (no impl, by design) |
| Typed-node taxonomy guard | `_add_typed_node` chokepoint | ✗ absent |

## Code Examples

The typed-node chokepoint — the single highest-value pattern to port, because it is the
structural enforcement of "closed taxonomy, no vendor leakage" (constitution Principle 3).
Source: `…/ambev_inventory/inventory_graph.py:436`.

```python
def _add_typed_node(self, node_id: str, node_type: str, **attrs) -> None:
    """The ONLY path that adds nodes to self._graph."""
    if node_type not in NODE_TYPES:                 # closed enum guard
        raise ValueError(f"invalid node_type: {node_type!r} (must be one of {NODE_TYPES})")
    attrs["node_type"] = node_type
    self._graph.add_node(node_id, **attrs)
```

Deterministic, auditable suitability scoring — four named components summing to [0,1], each
a pure function of resolved state, never raising on a partial entity. Source:
`…/ambev_inventory/inventory_graph.py:1557`. The four components (`class`, `no_blockers`,
`leaf`, `resolved_meta`) and the `1/(1+upstream_count)` leaf attenuation are generic; the
`migration_class` claim strings are project values that should come from config.

The extension's existing stdlib cycle detector (the reason NetworkX is unnecessary) —
iterative DFS with an explicit recursion-stack, bounded member echo. Source:
`…/extensions/data-migration/engine/dependency_graph.py:120`.

```python
def detect_cycle(edges):
    adjacency = {}
    for edge in edges:
        adjacency.setdefault(edge.from_, []).append(edge.to)
        adjacency.setdefault(edge.to, [])
    WHITE, GREY, BLACK = 0, 1, 2
    color = {n: WHITE for n in adjacency}
    # ... iterative DFS; on a GREY back-edge raise DEPENDENCY_CYCLE with bounded members
```

## Recommendations

1. **Create `engine/inventory/` as a new generic package, rebuilt on the existing stdlib
   idioms — do not vendor NetworkX.** (Constitution: stdlib-first coding standard; "Requires
   Human Approval" lists adding heavy deps.) The source uses NetworkX only in one file and
   only for `ancestors`/`descendants`/`find_cycle`/`topological_sort`/`shortest_path` — all
   of which the extension already has stdlib equivalents for (or are ~30-line stdlib graph
   algorithms). Building on `dependency_graph.py` avoids both a new dependency and a parallel
   second graph implementation. Adding NetworkX would otherwise need operator sign-off.

2. **Consume the extension's `backends.types.EntityRecord` / `DependencyEdge` and the
   `EntitySource` role — not the source's richer record.** (Principle 3: backend-agnostic by
   contract; single-writer rule.) The graph should read entities through `EntitySource` so it
   inherits the same disk-and-backend-are-truth idempotency the rest of the engine has. If a
   resolved/precedence view is needed, add the `sources`/`resolved` fields to the
   extension's record behind a feature-flagged loader, rather than importing the source's
   shape.

3. **Port these source-agnostic assets directly:** the typed-node chokepoint + closed
   `NODE_TYPES` enum; the `requires`/`blockers`/`blocked_root_cause` chain logic; the
   four-component `suitability_score`; the source-precedence resolver (with the precedence
   tuple itself as config); the conflict classifier; and the mermaid/dot/d3 renderers with
   the `RenderTooLarge` budget guard. These carry no vendor assumptions and map onto the
   constitution's "fail visibly" (Principle 6) and closed-taxonomy (Principle 3) principles.

4. **Push every project-specific input behind a documented interface (the extension's whole
   reason to exist).** (Principle 3.) Specifically:
   - `TERMINAL_PHASES`, `DEFAULT_NEXT_PHASE_MAP`, `DEFAULT_SKILL_MAP` → read from
     `contracts/migration-phases.yaml` (the contract already models phase enums + driver
     bindings). Do not hardcode phase names.
   - `graph_extractor`'s CSV column schema + `source_type` enum → an injected lineage-format
     descriptor (or keep the parser but parameterize `_REQUIRED_COLUMNS` / the regex). The
     parsing *mechanics* (paren-aware split, secret/verb drops, path canonicalization) stay.
   - `SOURCE_PRECEDENCE` → constructor/config parameter (already partly is: the source takes
     a `blocker_classifier=` callable — extend that injection pattern to precedence).
   - **Do not port `inventory_sync.py`, `central_schema.py`, or `iris_probe.py`.** These are
     the consumer's enumerate/probe drivers. The extension already defines that seam
     (bootstrap's injected `enumerate_driver` / `lineage_driver`); document a third
     "deployment probe" driver role for `is_migrated`.

5. **Route the task-tracker overlay through the existing `engine/backends/` roles, not a
   re-vendored beads client.** (Principle 3; single-writer rule.) Replace the source's
   `_beads.py` + `load_beads_overlay` with a read through `StatusSink`/`EntityRegistrar` so
   the beads-vs-adev-native choice stays the consumer's, per the constitution's
   backend-agnostic contract.

6. **Add the inventory CLI as `engine/bin/inventory_query.py` following the existing CLI
   conventions** (argv flags, `--dry-run`, structured JSON on stdout, named error codes,
   exit 0/1/2/3). (Coding Standards: CLIs section.) Port the verb set but drop project-only
   filters (`--country`, `--source-repo`) to a generic `--attr key=value` filter, and make
   the `refresh` verb dispatch the injected enumerate/probe drivers rather than a hardwired
   warehouse connection.

7. **Sequence the work so it lands behind the existing tests-and-fixtures autonomy lane.**
   (Architecture Boundaries: "Adding tests and fixtures" is autonomous; changing the
   phase-contract schema or backend interfaces "Requires Human Approval".) The port can
   proceed autonomously *as long as* it consumes the existing contract/role shapes unchanged;
   if a richer `EntityRecord` (resolved/sources) is required, that record/interface change
   needs operator approval first.

## References

Source project (reference implementation — read-only, not a runtime dependency):
- `…/.context-index/scripts/src/ambev_inventory/__init__.py` — public API surface (v0.2.0)
- `…/.context-index/scripts/src/ambev_inventory/inventory_graph.py` — `InventoryGraph` core
  (typed-node chokepoint `:436`; `_emit_topology_edges` `:609`; `ready` `:1646`;
  `score_components` `:1557`; renderers `to_mermaid` `:2298` / `to_dot` `:2425` /
  `to_d3_json` `:2468`)
- `…/.context-index/scripts/src/ambev_inventory/graph_extractor.py` — lineage CSV parser
- `…/.context-index/scripts/src/ambev_inventory/types.py` — return shapes + closed enums
  (`TERMINAL_PHASES` `:50`, `DEFAULT_NEXT_PHASE_MAP` `:64`, `DEFAULT_SKILL_MAP` `:83`)
- `…/.context-index/scripts/src/ambev_inventory/bin/inventory_query.py` — multi-verb CLI
- `…/.context-index/scripts/src/ambev_inventory/bin/inventory_sync.py` — source-coupled sync
  (do not port)
- `…/.context-index/scripts/src/ambev_inventory/central_schema.py`,
  `…/iris_probe.py`, `…/_beads.py` — project-specific source/probe/tracker glue (do not port)
- `…/.context-index/scripts/src/ambev_inventory/conflicts.py`,
  `…/lineage_merge.py`, `…/validator.py`, `…/read_set.py` — supporting capabilities

Target extension:
- `/Users/dpavancini/Development/Indicium-RD/adev-migration-extension/extensions/data-migration/engine/dependency_graph.py`
- `/Users/dpavancini/Development/Indicium-RD/adev-migration-extension/extensions/data-migration/engine/backends/roles.py`
- `/Users/dpavancini/Development/Indicium-RD/adev-migration-extension/extensions/data-migration/engine/backends/types.py`
- `/Users/dpavancini/Development/Indicium-RD/adev-migration-extension/extensions/data-migration/skills/migrate-bootstrap/bootstrap.py`
- `/Users/dpavancini/Development/Indicium-RD/adev-migration-extension/extensions/data-migration/engine/pyproject.toml`
- `/Users/dpavancini/Development/Indicium-RD/adev-migration-extension/extensions/data-migration/contracts/migration-phases.yaml`

Constitution: `/Users/dpavancini/Development/Indicium-RD/adev-migration-extension/CLAUDE.md`
(Principles 1 delegation-only, 2 disk+backend truth, 3 backend/tooling-agnostic, 6 fail
visibly; Coding Standards stdlib-first CLIs; Architecture Boundaries approval matrix).
