"""Fixture environment for the migrate-orchestrate fixture-target acceptance.

Builds an isolated, on-disk project root that wires the *real* engine CLIs
(``phase_ready`` / ``next_action`` / ``probe_phase`` / ``get_phase`` / ``stamp`` /
``project_status``) and the ``orchestrate.py`` helper against the vendored
``fixtures/adev-migrations-eval`` charter topology — with **no network, cloud, or
database** involved.

The eval charter (per ``bootstrap``'s fixture) registers the
``transformation_pipeline`` dbt set. For the orchestrate acceptance we additionally
seed the **ingestion** layer the contract declares (``ingestion_pipeline``), because
its first phase ``ENUMERATE`` is a ``cli`` driver with no probe — the cleanest
"advance one entity a phase via a dispatched ``cli`` driver" the charter mandates.

The contract used is the real ``extensions/data-migration/contracts/migration-phases.yaml``,
copied into the temp root so the engine path-safety guard sees a project-root
descendant. Entities live in an in-process ``FakeBackend`` (all three roles), the
single source of truth for ``phase_ready`` / ``project_status``; phase transitions
go through the real ``stamp`` writer into a ``lifecycle-state`` log under the temp
root.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from backends.fake import FakeBackend
from backends.types import EntityRecord

# tests/fixtures/ -> tests/ -> migrate-orchestrate/ -> skills/ -> data-migration/
_DATA_MIGRATION = Path(__file__).resolve().parents[4]
_REAL_CONTRACT = _DATA_MIGRATION / "contracts" / "migration-phases.yaml"

CONTRACT_REL = "contracts/migration-phases.yaml"
LOG_DIR_REL = "lifecycle-state"

# One ingestion entity whose first phase (ENUMERATE) is a `cli` driver with no
# probe — the dispatched-cli advance the charter contract requires.
INGESTION_ENTITY = "ingestion_pipeline:src_customers"


@dataclass
class EvalEnv:
    """A wired fixture environment for one acceptance run."""

    project_root: str
    contract: str
    log_dir: str
    backend: FakeBackend


def make_env(tmp_path: Path, *, seed: bool = True) -> EvalEnv:
    """Materialize a temp project root with the real contract and a seeded backend.

    When ``seed`` is True the ingestion entity is registered in the backend (the
    ``migrate-bootstrap`` precondition, stood in for here by a direct registrar
    call over the same ``EntityRegistrar`` role). When ``seed`` is False the
    backend is empty — used to assert the empty-frontier → ``/migrate-bootstrap``
    stop behavior.
    """
    root = tmp_path / "proj"
    (root / "contracts").mkdir(parents=True)
    (root / LOG_DIR_REL).mkdir(parents=True)
    shutil.copyfile(_REAL_CONTRACT, root / CONTRACT_REL)

    backend = FakeBackend()
    if seed:
        backend.register_entities(
            [EntityRecord(id=INGESTION_ENTITY, entity_type="ingestion_pipeline")]
        )

    return EvalEnv(
        project_root=str(root),
        contract=str(root / CONTRACT_REL),
        log_dir=str(root / LOG_DIR_REL),
        backend=backend,
    )
