"""``phase_ready`` CLI tests: frontier membership, terminal exclusion, the
readiness-gate hold/release, idempotent byte-identical reads, and the store-backed
default source (``--store-dir``).

The CLI is driven through ``run(args, source=...)`` with an injected ``FakeBackend``
for the gate/terminal/idempotency cases (no concrete backend or network touched). The
default source — when none is injected — is now an ``InventoryStoreSource`` reading the
inventory store at ``--store-dir`` (default ``inventory``).
"""

import json

import phase_ready
from backends.fake import FakeBackend
from backends.types import EntityRecord
from inventory.record import StoreRecord
from inventory.store import InventoryStore
from lifecycle_log import append_transition


def _contract(tmp_path):
    p = tmp_path / "contracts" / "migration-phases.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        "schema: migration-phases@1\n"
        "entity_types:\n"
        "  ingestion_pipeline:\n"
        "    phases:\n"
        "      - name: ENUMERATE\n"
        "        driver: {name: enum, kind: cli, command: ['migrate','enumerate','{slug}']}\n"
        "      - name: LOAD\n"
        "        driver: {name: load, kind: cli, command: ['migrate','load','{slug}']}\n"
        "      - name: VERIFY\n"
        "        driver: {name: verify, kind: cli, command: ['migrate','verify','{slug}']}\n"
        "  transformation_pipeline:\n"
        "    phases:\n"
        "      - name: MODEL\n"
        "        driver: {name: model, kind: skill, command: ['migrate','model','{slug}']}\n"
        "      - name: GENERATE\n"
        "        driver: {name: gen, kind: skill, command: ['migrate','gen','{slug}']}\n"
        "      - name: BUILD\n"
        "        driver: {name: build, kind: cli, command: ['dbt','build','{slug}']}\n"
        "      - name: TEST\n"
        "        driver: {name: test, kind: cli, command: ['dbt','test','{slug}']}\n"
        "dependencies:\n"
        "  default_required_upstream_phase: VERIFY\n",
        encoding="utf-8",
    )
    return p


def _log_dir(tmp_path):
    d = tmp_path / "lifecycle-state"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _stamp(tmp_path, log_dir, entity, to):
    slug = entity.split(":", 1)[1]
    append_transition(tmp_path, log_dir / f"{slug}.jsonl", entity=entity, from_="P_UNKNOWN", to=to)


def _args(tmp_path, contract, log_dir):
    return phase_ready._build_parser().parse_args(
        ["--project-root", str(tmp_path), "--contract", str(contract), "--log-dir", str(log_dir)]
    )


def _backend_with(*entities):
    be = FakeBackend()
    be.register_entities(list(entities))
    return be


def test_ready_includes_only_gated_frontier(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    # order_summary depends on stg_orders; stg_orders is at LOAD (< VERIFY gate).
    be = _backend_with(
        EntityRecord(id="ingestion_pipeline:stg_orders", entity_type="ingestion_pipeline"),
        EntityRecord(
            id="transformation_pipeline:order_summary",
            entity_type="transformation_pipeline",
            upstreams=["ingestion_pipeline:stg_orders"],
        ),
    )
    _stamp(tmp_path, log_dir, "ingestion_pipeline:stg_orders", "LOAD")

    code = phase_ready.run(_args(tmp_path, contract, log_dir), source=be)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    ids = {r["entity"] for r in out["frontier"]}
    # stg_orders (next ENUMERATE→LOAD..., no upstreams) is dispatchable.
    assert "ingestion_pipeline:stg_orders" in ids
    # order_summary is gated out (upstream below VERIFY).
    assert "transformation_pipeline:order_summary" not in ids


def test_ready_releases_when_upstream_verified(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    be = _backend_with(
        EntityRecord(id="ingestion_pipeline:stg_orders", entity_type="ingestion_pipeline"),
        EntityRecord(
            id="transformation_pipeline:order_summary",
            entity_type="transformation_pipeline",
            upstreams=["ingestion_pipeline:stg_orders"],
        ),
    )
    _stamp(tmp_path, log_dir, "ingestion_pipeline:stg_orders", "VERIFY")

    code = phase_ready.run(_args(tmp_path, contract, log_dir), source=be)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    rows = {r["entity"]: r["next_phase"] for r in out["frontier"]}
    assert rows["transformation_pipeline:order_summary"] == "MODEL"


def test_terminal_entity_excluded(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    be = _backend_with(
        EntityRecord(id="ingestion_pipeline:done_src", entity_type="ingestion_pipeline"),
    )
    _stamp(tmp_path, log_dir, "ingestion_pipeline:done_src", "VERIFY")  # terminal of ingestion enum

    code = phase_ready.run(_args(tmp_path, contract, log_dir), source=be)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    ids = {r["entity"] for r in out["frontier"]}
    assert "ingestion_pipeline:done_src" not in ids


def test_idempotent_byte_identical_reads(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    be = _backend_with(
        EntityRecord(id="ingestion_pipeline:a", entity_type="ingestion_pipeline"),
        EntityRecord(id="ingestion_pipeline:b", entity_type="ingestion_pipeline"),
    )
    _stamp(tmp_path, log_dir, "ingestion_pipeline:a", "ENUMERATE")
    _stamp(tmp_path, log_dir, "ingestion_pipeline:b", "LOAD")

    phase_ready.run(_args(tmp_path, contract, log_dir), source=be)
    first = capsys.readouterr().out
    phase_ready.run(_args(tmp_path, contract, log_dir), source=be)
    second = capsys.readouterr().out
    assert first == second


# ---------------------------------------------------------------------------
# Store-backed default source (--store-dir). No injected source -> the CLI
# constructs an InventoryStoreSource reading the inventory store.
# ---------------------------------------------------------------------------


def _store_args(tmp_path, contract, log_dir, store_dir):
    return phase_ready._build_parser().parse_args(
        [
            "--project-root",
            str(tmp_path),
            "--contract",
            str(contract),
            "--log-dir",
            str(log_dir),
            "--store-dir",
            store_dir,
        ]
    )


def test_default_source_reads_store(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    # Seed the inventory store (NOT a backend); the CLI default source must read it.
    InventoryStore(tmp_path, "inventory").write(
        [
            StoreRecord(id="ingestion_pipeline:stg_orders", entity_type="ingestion_pipeline"),
            StoreRecord(
                id="transformation_pipeline:order_summary",
                entity_type="transformation_pipeline",
                upstreams=["ingestion_pipeline:stg_orders"],
            ),
        ]
    )
    _stamp(tmp_path, log_dir, "ingestion_pipeline:stg_orders", "VERIFY")

    # No source injected: default = InventoryStoreSource over --store-dir.
    code = phase_ready.run(_store_args(tmp_path, contract, log_dir, "inventory"))
    assert code == 0
    rows = {r["entity"]: r["next_phase"] for r in json.loads(capsys.readouterr().out)["frontier"]}
    assert rows["transformation_pipeline:order_summary"] == "MODEL"


def test_empty_store_empty_frontier_exit0(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    # An absent/empty store yields an empty frontier, reported, exit 0 (not an error).
    code = phase_ready.run(_store_args(tmp_path, contract, log_dir, "inventory"))
    assert code == 0
    assert json.loads(capsys.readouterr().out)["frontier"] == []


def test_no_backend_flag(tmp_path):
    # Topology no longer comes from the task backend: the misleading --backend flag is
    # removed from this read CLI.
    import pytest

    with pytest.raises(SystemExit):
        phase_ready._build_parser().parse_args(["--backend", "fake"])
