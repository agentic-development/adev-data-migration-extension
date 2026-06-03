# Test fixtures

## `adev-migrations-eval/` (git submodule)

A pinned submodule of [`agentic-development/adev-migrations-eval`](https://github.com/agentic-development/adev-migrations-eval)
— a self-contained data-migration project that is the **eval / test target** for this extension.

### Why it fits

It is a real legacy → modern data-pipeline migration, which is exactly what our extension
orchestrates:

| Our migration model | adev-migrations-eval |
|---|---|
| Source system | `legacy/` — `config.yaml`-driven Python ETL (`pipeline.py`, `loaders.py`, `transforms.py`) over `data/source/*.csv` |
| Migration entities | the config-driven transforms / staging steps being moved |
| Target framework | `dbt_project/` — dbt + DuckDB (staging models `stg_customers/orders/products` → mart `order_summary`) |
| Lineage / inventory | the legacy-config → dbt-model mapping (its own TODO #4 "deprecation report" describes this) |
| RED/GREEN verify | `compare_outputs.py` diffs legacy vs modern output |

This lets us drive the engine + `migrate-bootstrap` / `migrate-orchestrate` against a genuine
consumer project instead of synthetic logs: install the extension into the submodule, author a
phase contract + drivers targeting `legacy → dbt`, and run the skills.

### Working with it

```bash
# First checkout after cloning this repo:
git submodule update --init fixtures/adev-migrations-eval

# Reset the fixture to its pinned upstream state between eval runs
git submodule update --force fixtures/adev-migrations-eval

# Run its own pipelines (see its README)
cd fixtures/adev-migrations-eval && pip install -r requirements.txt && python run_legacy.py
```

Artifacts our skills generate **inside** the fixture (its `.context-index/`, lifecycle logs,
inventory) are scratch state for testing — they are not committed to this repo (only the submodule
commit pointer is). Treat the fixture as a disposable consumer sandbox.

### Bumping the pin

```bash
cd fixtures/adev-migrations-eval && git fetch && git checkout <new-sha> && cd -
git add fixtures/adev-migrations-eval && git commit -m "chore: bump eval fixture pin"
```
