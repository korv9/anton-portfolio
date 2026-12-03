# The platform as a package

`platform/` is one installable import root (`pyproject.toml`): the shared code in `helpers`, and
the layers `bronze`, `silver`, `gold` and `orchestration`. Scripts import
`helpers.storage.rawstore` or `bronze.job_assistant.ads` instead of editing `sys.path` or working
out their own paths.

```bash
pip install --require-hashes -r platform/requirements-ci.lock
pip install --require-hashes -r platform/requirements-dev.lock
pip install --no-deps --no-build-isolation -e .
lint-imports
```

## Layers

A layer may import the layers below it, never one above; `lint-imports` enforces both
contracts in CI (`[tool.importlinter]` in `pyproject.toml`).

| Medallion layer | May import |
|---|---|
| `orchestration` | everything below |
| `gold` | silver, bronze, helpers |
| `silver` | bronze, helpers |
| `bronze` | helpers |
| `helpers` | nothing of the layers |

| Helper layer | Holds |
|---|---|
| `helpers.publish` | the catalogue, releases, restore and retention |
| `helpers.storage` | the raw store, the R2 uploader, the warehouse backup |
| `helpers.validation` | the raw contract, raw payload checks, the quality gate (`dq_gate`), delivery freshness |
| `helpers.core` | `config` (paths, environment), `io` (JSON, hashing), `db` (the warehouse) |

The dbt project is `platform/` itself: `dbt_project.yml` takes the layer folders as model paths,
and `.dbtignore` keeps the scripts beside the models out of dbt. Scripts are run as files
(`python platform/gold/job_assistant/export.py`) by `platform/orchestration/pipeline.py`.

Allegora's search image copies `helpers/chunking.py` and `gold/allegora/` in the same layout, so
its imports work unchanged in Cloud Run.

In a Git worktree, `pip install -e .` may point the package at another checkout; run Python there
with `PYTHONPATH=platform` ([development.md](development.md)). The Python tests put `platform/`
first themselves (`platform/tests/conftest.py`).
