<!-- Synced from .context-index/constitution.md by adev. Do not edit above the User Additions line. -->

# Constitution: adev-data-migration-extension

## Identity

adev-data-migration-extension is the development repository for a **generic, reusable adev
extension for data-pipeline migrations**. It packages two orchestration skills —
`migrate-bootstrap` (a set-level charter scaffolder) and `migrate-orchestrate` (a
state-machine-driven migration coordinator) — together with a generic state-machine engine and
a task-backend abstraction, so any data-pipeline migration project can install the capability
from scratch. The capability was first built for the prior data-pipeline migration engagement; this repo generalizes it,
stripping every project-specific assumption (source system, source tech, cloud, target framework,
task backend) behind documented extension points. The repo dogfoods adev to build the extension.

## Non-Negotiable Principles

1. **Delegation-only orchestration ("follow the playbooks").** The orchestrator is a coordinator.
   For each `(entity, phase)` it dispatches the named driver resolved from the `SKILL_BY_PHASE`
   map and **never does a phase's work itself**. No generic-agent improvisation that bypasses the
   driver chain. On an unresolved driver it hard-stops — it never invents a fallback.
2. **Disk + backend are the only truth (idempotency).** There is no orchestrator-private state.
   Phase state is read every turn from the lifecycle log + task backend; re-running is idempotent
   and resumes from any phase or blocked point. **Probe before dispatch:** never run a phase whose
   source-of-truth probe already holds; trust a re-read of state, never a subagent's `done` claim.
3. **Backend- and tooling-agnostic by contract.** Source enumeration, lineage derivation, artifact
   generation, CI gating, phase probes, and the task backend are **extension points behind
   documented interfaces**. The core never hardcodes a vendor (no Databricks/ADF/beads/specific
   target-framework assumptions). New consumers supply drivers; they do not edit the engine.
4. **Credentials by name only.** Dispatch prompts, evidence, and commits reference credentials by
   environment-variable **name** — never an inlined literal token, cookie, or bearer value.
5. **No AI attribution in commits or PRs.** Provenance is tracked via adev trailers
   (`Author-type`, `Operator`); AI-attribution trailers are never injected into commits, PRs, or
   phase evidence.
6. **Fail visibly, never silently.** Dropped enumeration tails, missing upstreams, deferred edges,
   and blocked phases are recorded (blocker records / labels / summary fields) — never silently
   truncated. A bounded run reports exactly what it excluded.

## Coding Standards

### Language and Runtime

- **Primary languages:** Python 3.11+ (state-machine engine, CLIs), Node.js ≥18 (`.mjs` stampers
  and adev interop), Markdown (skills, domain profile, docs).
- **Runtime:** local CLI / agent harness. Zero network calls in the engine core.
- **Package manager:** `uv`/`pip` for Python, `npm` for Node.

### Conventions

- **Naming:** kebab-case for skill and extension names; snake_case for Python; lowerCamel for JS.
- **CLIs:** argv-style flags, a `--dry-run` that writes nothing, and a structured JSON summary on
  stdout. Engine scripts are stdlib-first with no heavy dependencies.
- **Skills:** every `SKILL.md` carries `name` + `description` frontmatter, an announce-at-start
  line, explicit invocation modes, and Idempotency + `--dry-run` sections.
- **Error handling:** fail fast with a named error code and the missing/conflicting field; partial
  batch operations continue past a single failure and record it.
- **Path safety:** validate every path is a project-root descendant; reject `..`, absolute escapes,
  and unresolved symlinks at dispatch time.

### Patterns to Follow

- Single-writer rule: each piece of derived state has exactly one writing CLI (no out-of-band edits).
- Pluggable drivers resolved through one map; the engine is generic, the drivers are project-supplied.

### Anti-Patterns to Avoid

- Hardcoding a source system, cloud, target framework, or task backend into the engine or skills.
- Inlining a phase's work into the orchestrator.
- Keeping orchestrator state in memory across turns.

## Architecture Boundaries

### Requires Human Approval

- Changing the phase-contract schema (`contracts/migration-phases.yaml`) or the `SKILL_BY_PHASE`
  contract shape.
- Adding or changing a task-backend adapter interface.
- Breaking the `adev-extension.yaml` manifest schema or the install/bootstrap contract.
- Publishing or releasing the extension (version bump + tag).

### Autonomous (Agent May Decide)

- Adding tests and fixtures.
- Generalizing a hardcoded value into a config/extension point.
- Refactoring within an engine module without changing its public CLI/contract.
- Updating internal documentation and examples.

## Context Routing

| Context Need | Location |
|-------------|----------|
| The distributable extension | `extensions/data-migration/` |
| Extension manifest | `extensions/data-migration/adev-extension.yaml` |
| Migration skills | `extensions/data-migration/skills/{migrate-bootstrap,migrate-orchestrate}/SKILL.md` |
| State-machine engine | `extensions/data-migration/engine/` |
| Phase contract template | `extensions/data-migration/contracts/migration-phases.yaml` |
| Task-backend adapters | `extensions/data-migration/engine/backends/` |
| Domain profile | `extensions/data-migration/domain/` |
| adev framework (reference) | `~/.claude/plugins/cache/agentic-development/adev/` |
| Origin implementation (reference, do not depend on) | `(internal origin reference — not distributed)` |

## Quality Gates

```bash
# Tests (Python engine)
pytest -q

# Linter
ruff check .
```

## Context Index

This project uses the Agentic Development Framework (adev).
- Constitution: `.context-index/constitution.md`
- Manifest: `.context-index/manifest.yaml`
- Platform: Python 3.11+ / Node.js ≥18 · adev extension (Claude Code plugin) · pytest + node:test · domain: software (the shipped extension's profile extends data-engineering)
- Available skills: /adev:brainstorm, /adev:specify, /adev:review-specs, /adev:plan, /adev:implement, /adev:validate, /adev:debug, /adev:issues, /adev:hygiene

## Task Management
<!-- BEGIN TASK MANAGEMENT -->
Issues are tracked using the `json` backend (`.context-index/tasks/tasks.json`).
- Use `/adev:issues` to create, update, and close issues interactively.
- `/adev:plan` and `/adev:implement` create and update issues automatically as work progresses.

The shipped extension itself is task-backend-agnostic: it provides a backend interface with both a
beads adapter and an adev-native adapter. This repo's own choice of `json` does not constrain consumers.
<!-- END TASK MANAGEMENT -->

# User Additions
<!-- Content below is preserved across syncs. Add Claude-specific instructions here. -->
