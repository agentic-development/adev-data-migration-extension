# Golden Sample: Reference Phase Contract (`migration-phases@1`)

This is the canonical **phase-contract** shape a consumer adapts when they install the
`data-migration` extension. A phase contract declares, per entity type, the ordered phases an
entity walks through, each phase's `driver` (the unit of work `migrate-orchestrate` dispatches)
and optional `probe` (the source-of-truth check that lets the orchestrator skip an
already-satisfied phase). Copy it, rename the entity types and phases to your pipeline's shape,
and point each driver `command` at your own tooling — the schema concepts stay vendor-neutral
(no source system, cloud, or target framework appears as a field name or phase name).

The contract below is the reference target used by the `adev-migrations-eval` fixture (a legacy
CSV-batch pipeline migrated to dbt + DuckDB). Tool names such as `dbt` appear only inside example
`command` argv **values** authored for that specific fixture run — never as schema concepts.

```yaml
schema: migration-phases@1

entity_types:

  # An ingestion pipeline: one per legacy source table. Enumerated from the legacy
  # config, its rows are loaded into the target warehouse, then the landed data is
  # verified against the source.
  ingestion_pipeline:
    phases:
      - name: ENUMERATE
        driver:
          name: enumerate_sources
          kind: cli
          command: ["migrate", "enumerate", "ingestion", "{slug}"]

      - name: LOAD
        probe:
          kind: cli
          command: ["migrate", "probe", "loaded", "{slug}"]
          reached_when: exit_zero
        driver:
          name: load_source
          kind: cli
          command: ["migrate", "load", "{entity}", "{slug}"]

      - name: VERIFY
        probe:
          kind: cli
          command: ["migrate", "probe", "verified", "{slug}"]
          reached_when: stdout_json_true
        driver:
          name: verify_landing
          kind: cli
          command: ["migrate", "verify", "{entity}", "{slug}"]

  # A transformation pipeline: one per derived model. Models the source-to-target
  # shape, generates the target transformation, builds it, and tests the result.
  transformation_pipeline:
    phases:
      - name: MODEL
        driver:
          name: model_shape
          kind: skill
          command: ["migrate", "model", "{entity}", "{slug}"]

      - name: GENERATE
        driver:
          name: generate_target
          kind: skill
          command: ["migrate", "generate", "dbt", "{entity}", "{slug}"]

      - name: BUILD
        probe:
          kind: cli
          command: ["migrate", "probe", "built", "{slug}"]
          reached_when: exit_zero
        driver:
          name: build_target
          kind: cli
          command: ["dbt", "build", "--select", "{entity}"]

      - name: TEST
        probe:
          kind: cli
          command: ["migrate", "probe", "tested", "{slug}"]
          reached_when: stdout_json_true
        driver:
          name: test_target
          kind: cli
          command: ["dbt", "test", "--select", "{entity}"]

dependencies:
  # A downstream transformation cannot start until its upstream ingestion has landed
  # and verified its data. VERIFY is the gating phase in the ingestion enum.
  default_required_upstream_phase: VERIFY
```

## How a consumer adapts this

1. Replace `ingestion_pipeline` / `transformation_pipeline` with your own entity types.
2. Rename the phases to your pipeline's lifecycle (keep them as neutral verbs, not vendor terms).
3. Point each `driver.command` (and `probe.command`) at your own CLI, skill, or pipeline — the
   `{entity}`, `{slug}`, `{entity_type}` tokens are substituted by the orchestrator at dispatch
   time, never by the loader.
4. Set `dependencies.default_required_upstream_phase` to the phase that gates downstream work.

Tokens are runtime substitutions; the loader treats the contract as static data only.
