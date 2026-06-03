# adev-data-migration-extension

Development repository for a **generic, reusable [adev](https://agentic-dev.org) extension** for
data-pipeline migrations.

It packages the migration-orchestration capability originally built for the prior data-pipeline migration engagement —
the `migrate-bootstrap` and `migrate-orchestrate` skills plus their state-machine engine — into a
distributable adev extension that any data-pipeline migration project can install from scratch,
stripped of all project-specific (ADF / Databricks / target-framework / single-backend) detail.

## Layout

```
extensions/data-migration/      # the distributable extension (the product)
  adev-extension.yaml           #   manifest (provides: skills, domain-profile, governance, samples)
  domain/                       #   migration domain profile (templates, gates, reviewers)
  skills/                       #   migrate-bootstrap, migrate-orchestrate (SKILL.md)
  engine/                       #   generic state-machine engine + task-backend adapters
  contracts/                    #   migration-phases.yaml phase-contract template
  bin/install-engine.sh         #   bootstrap that copies the engine into a consumer's .context-index/
.context-index/                 # this repo dogfoods adev to build the extension
```

## Status

Work in progress. See `.context-index/specs/` for the live plan.
