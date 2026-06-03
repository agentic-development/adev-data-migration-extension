"""migrate-orchestrate skill package.

Houses the stdlib-first ``orchestrate.py`` decision helper the SKILL.md CLI
surface relies on. The skill itself (SKILL.md) is delegation-only: for each
``(entity, phase)`` it dispatches the engine-resolved per-phase driver and never
does a phase's work itself (constitution Principle 1). The deterministic
decision logic — frontier→dispatch-set computation, probe-before-dispatch,
driver-kind routing, record-by-re-read reconciliation, prompt sanitization +
path validation, macro sub-step resolution, parallel scheduling, loop-stop and
JSON-summary shaping — lives here so the behavioral contract is unit-testable
independent of the markdown.
"""
