"""migrate-bootstrap skill package.

Houses the stdlib-first ``bootstrap.py`` orchestration helper the SKILL.md CLI
surface relies on. The skill itself (SKILL.md) is delegation-only: it dispatches
the project-supplied enumerate/lineage drivers and the task-backends
``EntityRegistrar`` and never implements a stage inline.
"""
