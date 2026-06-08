"""``DEFAULT_LOG_DIR`` namespace + single-source guard.

The migration phase log must default to the migration engine's OWN namespace
(``.context-index/migration-state/``), never adev's ``.context-index/lifecycle-state/``.
adev is the sole writer of ``lifecycle-state/`` (its spec lifecycle log), and a
``pipeline``-kind driver authors an adev spec named after the migration entity — so a
shared default would land both writers in the literally same ``<slug>.jsonl`` and
pollute adev's log with foreign ``phase_transition`` events. This test locks both the
value and the single-source rule (every CLI imports the one canonical constant rather
than redefining it, so the default can never drift per-CLI again).
"""

import importlib

import lifecycle_log

# The seven engine CLIs that expose a ``--log-dir`` default.
_CLIS = (
    "get_phase",
    "next_action",
    "phase_backlog",
    "phase_blocked",
    "phase_ready",
    "project_status",
    "stamp",
)


def test_canonical_default_is_migration_state_namespace():
    assert lifecycle_log.DEFAULT_LOG_DIR == ".context-index/migration-state"


def test_default_is_not_adev_lifecycle_state():
    # The whole point of the isolation: never default into adev's namespace.
    assert "lifecycle-state" not in lifecycle_log.DEFAULT_LOG_DIR


def test_every_cli_shares_the_one_canonical_constant():
    # Single-source rule: each CLI re-exports lifecycle_log's value, not a private
    # literal. Identity (``is``) proves the import binding, not a coincidental copy.
    for name in _CLIS:
        mod = importlib.import_module(name)
        assert hasattr(mod, "DEFAULT_LOG_DIR"), f"{name} lost its DEFAULT_LOG_DIR export"
        assert mod.DEFAULT_LOG_DIR is lifecycle_log.DEFAULT_LOG_DIR, (
            f"{name}.DEFAULT_LOG_DIR is not the canonical lifecycle_log constant"
        )
