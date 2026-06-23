"""``phase_blocked`` CLI tests: each classified reason, precedence, counted reason
sets, the caught per-entity exit-3 (no-driver), the bounded dangling-upstream id, and
exit 0 on tolerated faults.

Driven through ``run(args, source=...)`` with an injected ``FakeBackend``.
"""

import json

import dependency_graph as dg
import phase_blocked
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
    return phase_blocked._build_parser().parse_args(
        ["--project-root", str(tmp_path), "--contract", str(contract), "--log-dir", str(log_dir)]
    )


def _backend_with(*entities):
    be = FakeBackend()
    be.register_entities(list(entities))
    return be


def test_upstream_not_ready_names_blocking_upstream(tmp_path, capsys):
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
    _stamp(tmp_path, log_dir, "ingestion_pipeline:stg_orders", "LOAD")  # below VERIFY

    code = phase_blocked.run(_args(tmp_path, contract, log_dir), source=be)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    unr = {r["entity"]: r for r in out["upstream_not_ready"]}
    assert "transformation_pipeline:order_summary" in unr
    assert unr["transformation_pipeline:order_summary"]["blocking_upstreams"] == [
        "ingestion_pipeline:stg_orders"
    ]
    assert out["counts"]["upstream_not_ready"] == 1


def test_dangling_upstream_bounded_id(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    be = _backend_with(
        EntityRecord(
            id="transformation_pipeline:order_summary",
            entity_type="transformation_pipeline",
            upstreams=["ingestion_pipeline:ghost"],  # no registry entry
        ),
    )

    code = phase_blocked.run(_args(tmp_path, contract, log_dir), source=be)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    dang = {r["entity"]: r for r in out["dangling_upstreams"]}
    assert "transformation_pipeline:order_summary" in dang
    missing = dang["transformation_pipeline:order_summary"]["missing_upstreams"]
    assert missing == ["ingestion_pipeline:ghost"]
    assert all(len(m) <= 128 for m in missing)
    assert out["counts"]["dangling_upstreams"] == 1


def test_no_driver_catches_exit3(tmp_path, capsys, monkeypatch):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    be = _backend_with(
        EntityRecord(id="transformation_pipeline:order_summary", entity_type="transformation_pipeline"),
    )
    # Force the (entity_type, next_phase) binding to be absent → next_action would exit 3.
    monkeypatch.setattr(dg, "resolve_driver", lambda *a, **k: None)

    code = phase_blocked.run(_args(tmp_path, contract, log_dir), source=be)
    assert code == 0  # per-entity exit-3 is caught, does NOT set process exit
    out = json.loads(capsys.readouterr().out)
    nd = {r["entity"] for r in out["no_driver"]}
    assert "transformation_pipeline:order_summary" in nd
    assert out["counts"]["no_driver"] == 1


def test_terminal_entity_excluded_entirely(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    be = _backend_with(
        EntityRecord(id="ingestion_pipeline:done_src", entity_type="ingestion_pipeline"),
    )
    _stamp(tmp_path, log_dir, "ingestion_pipeline:done_src", "VERIFY")  # terminal

    code = phase_blocked.run(_args(tmp_path, contract, log_dir), source=be)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    everywhere = (
        {r["entity"] for r in out["dangling_upstreams"]}
        | {r["entity"] for r in out["no_driver"]}
        | {r["entity"] for r in out["upstream_not_ready"]}
    )
    assert "ingestion_pipeline:done_src" not in everywhere


def test_precedence_dangling_over_upstream_not_ready(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    # order_summary has one dangling upstream AND one not-verified upstream → dangling wins.
    be = _backend_with(
        EntityRecord(id="ingestion_pipeline:stg_orders", entity_type="ingestion_pipeline"),
        EntityRecord(
            id="transformation_pipeline:order_summary",
            entity_type="transformation_pipeline",
            upstreams=["ingestion_pipeline:ghost", "ingestion_pipeline:stg_orders"],
        ),
    )
    _stamp(tmp_path, log_dir, "ingestion_pipeline:stg_orders", "LOAD")

    code = phase_blocked.run(_args(tmp_path, contract, log_dir), source=be)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    dang = {r["entity"] for r in out["dangling_upstreams"]}
    unr = {r["entity"] for r in out["upstream_not_ready"]}
    assert "transformation_pipeline:order_summary" in dang
    # Appears once only — not also in upstream_not_ready.
    assert "transformation_pipeline:order_summary" not in unr


def test_grouped_counted_sets_shape(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    be = _backend_with(
        EntityRecord(id="ingestion_pipeline:a", entity_type="ingestion_pipeline"),
    )
    _stamp(tmp_path, log_dir, "ingestion_pipeline:a", "ENUMERATE")

    code = phase_blocked.run(_args(tmp_path, contract, log_dir), source=be)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    for key in ("dangling_upstreams", "no_driver", "upstream_not_ready", "counts"):
        assert key in out
    for key in ("dangling_upstreams", "no_driver", "upstream_not_ready"):
        assert out["counts"][key] == len(out[key])


# ---------------------------------------------------------------------------
# Store-backed default source (--store-dir).
# ---------------------------------------------------------------------------


def _store_args(tmp_path, contract, log_dir, store_dir):
    return phase_blocked._build_parser().parse_args(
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
    # Seed the store; default source (no injection) reads it via --store-dir.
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
    _stamp(tmp_path, log_dir, "ingestion_pipeline:stg_orders", "LOAD")  # below VERIFY

    code = phase_blocked.run(_store_args(tmp_path, contract, log_dir, "inventory"))
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    unr = {r["entity"] for r in out["upstream_not_ready"]}
    assert "transformation_pipeline:order_summary" in unr


def test_empty_store_empty_blocked_exit0(tmp_path, capsys):
    contract = _contract(tmp_path)
    log_dir = _log_dir(tmp_path)
    code = phase_blocked.run(_store_args(tmp_path, contract, log_dir, "inventory"))
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["counts"]["upstream_not_ready"] == 0
    assert out["counts"]["dangling_upstreams"] == 0
    assert out["counts"]["no_driver"] == 0


def test_no_backend_flag(tmp_path):
    import pytest

    with pytest.raises(SystemExit):
        phase_blocked._build_parser().parse_args(["--backend", "fake"])
