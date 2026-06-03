"""Eval-charter config + fake enumerate/lineage drivers over the vendored tree.

These deterministic readers walk the in-repo ``fixtures/adev-migrations-eval``
tree (the legacy ``config.yaml`` ingestion sources + the dbt model SQL) to
produce the candidate entity set and the lineage edges the fixture-target
acceptance test asserts on. They stand in for the *project-supplied* enumerate
and lineage drivers a real consumer would inject — the bootstrap helper only
dispatches them (delegation-only); it never reads the tree itself.

Entity-type mapping (per ``contracts/migration-phases.yaml``):

* dbt staging models (``models/staging/stg_*.sql``)  -> ``transformation_pipeline``
* dbt mart models    (``models/marts/*.sql``)        -> ``transformation_pipeline``

The legacy ``config.yaml`` ingestion sources map to ``ingestion_pipeline`` in a
full migration; the charter-level acceptance contract scopes the bootstrap to
the dbt set (the ``stg_* -> order_summary`` topology), so the enumerate driver
emits the four dbt entities and the lineage driver wires every staging model as
an upstream of every mart model — yielding exactly the three
``stg_* -> order_summary`` ``depends_on`` edges with no dangling upstream.

Path reads go through the engine's ``path_safety.safe_resolve`` so every fixture
path is asserted to be a project-root descendant before it is opened
(constitution path-safety; ``PATH_ESCAPE`` on an escape).
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Sequence

from backends.types import EntityRecord
from path_safety import safe_resolve

# tests/fixtures/ -> tests/ -> migrate-bootstrap/ -> skills/ -> data-migration/
# -> extensions/ -> <repo-root>
_REPO_ROOT = Path(__file__).resolve().parents[6]
_FIXTURE_ROOT = _REPO_ROOT / "fixtures" / "adev-migrations-eval"
_DBT_MODELS = _FIXTURE_ROOT / "dbt_project" / "models"

_TRANSFORMATION = "transformation_pipeline"


def eval_charter_config() -> Dict[str, object]:
    """Return the raw charter config for the eval fixture.

    Shaped for ``bootstrap.resolve_config``: it declares the (here symbolic)
    enumerate/lineage driver references and the in-process ``fake`` backend. The
    backend carries no credential literal — the fixture target needs none.
    """
    return {
        "charter": "adev-migrations-eval",
        "enumerate_driver": "fixtures.eval_charter_config:make_enumerate_driver",
        "lineage_driver": "fixtures.eval_charter_config:make_lineage_driver",
        "backend": {"backend": "fake"},
    }


def _model_slugs() -> Dict[str, List[str]]:
    """Discover dbt model slugs from the vendored tree, grouped by layer.

    Returns ``{"staging": [...], "marts": [...]}`` with slugs sorted ascending.
    Every path is validated as a project-root descendant before it is read.
    """
    groups: Dict[str, List[str]] = {"staging": [], "marts": []}
    for layer in groups:
        layer_dir = safe_resolve(_REPO_ROOT, _DBT_MODELS / layer)
        if not layer_dir.exists():
            continue
        for sql in sorted(Path(layer_dir).glob("*.sql")):
            # Containment check on each leaf before "reading" it.
            safe_resolve(_REPO_ROOT, sql)
            groups[layer].append(sql.stem)
    return groups


def make_enumerate_driver() -> Callable[[object], List[EntityRecord]]:
    """Build a fake enumerate driver that reads the dbt model tree.

    Emits one ``transformation_pipeline:<slug>`` candidate per discovered dbt
    model (staging + marts). The bootstrap helper stable-sorts the result, so
    discovery order does not matter.
    """

    def _enumerate(config: object) -> List[EntityRecord]:
        groups = _model_slugs()
        records: List[EntityRecord] = []
        for layer in ("staging", "marts"):
            for slug in groups[layer]:
                records.append(
                    EntityRecord(
                        id=f"{_TRANSFORMATION}:{slug}",
                        entity_type=_TRANSFORMATION,
                    )
                )
        return records

    return _enumerate


def make_lineage_driver() -> Callable[[EntityRecord], Sequence[str]]:
    """Build a fake lineage driver over the dbt tree.

    A mart model depends on every staging model (the ``stg_* -> order_summary``
    topology the charter contract mandates); a staging model has no upstreams.
    Reading the tree is deterministic and path-safe.
    """
    groups = _model_slugs()
    staging_ids = [f"{_TRANSFORMATION}:{slug}" for slug in groups["staging"]]
    mart_ids = {f"{_TRANSFORMATION}:{slug}" for slug in groups["marts"]}

    def _lineage(entity: EntityRecord) -> Sequence[str]:
        if entity.id in mart_ids:
            return list(staging_ids)
        return []

    return _lineage
