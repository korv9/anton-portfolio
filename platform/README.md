# Platform

Everything that produces data. The site consumes it and lives in `frontend/`.

## Layers

```
source -> bronze (warehouse/raw + staging views) -> silver -> gold -> release to R2 -> frontend
```

The folders follow the layers. Each layer holds its dbt models and the Python that belongs to
that step, one subfolder per subject. Bronze is the files on disk as fetched, never edited, and
the `stg_*` views that type them. Silver and gold are schemas in DuckDB. A file's layer decides
what it may import: a layer imports the layers below it and `helpers/`, never one above
(`lint-imports`, [package.md](../docs/platform/package.md)).

| Folder | What it holds |
|---|---|
| `orchestration/` | `pipeline.yml` (the subjects) and `pipeline.py` (the one command that runs them), the job search's near real-time flow (`realtime.py`) and its Airflow DAG (`dags/`), freshness and ingest status ([pipeline.md](../docs/platform/pipeline.md)) |
| `bronze/` | Fetching and staging. `jobtech/`: JobTech's archives, stream and search. `job_assistant/`: the ad store (`ads.py`), JobAd Links, the year of archive ads, the SCB register, annual reports, varsel and Bolagsverket. `sfs/`, `eu_ai_act/`: the laws behind Allegora. Each with its `sources.yml` and `stg_*` models |
| `silver/` | Conformed and enriched. `int_*` models (dbt Python models for the laws' paragraphs), and for the job search the feature catalogue and employer facts (`features.py`), name removal (`names.py`) and the employer's kind and industry (`industry.py`) |
| `gold/` | What readers get. The marts, and the exports that write the delivered files from them: `job_assistant/export.py`, `jobs/`, `market/`, `eu_ai_act/`. `allegora/`: the law corpora, the search index and service, the evals |
| `helpers/` | Shared code, installed as the `helpers` package: `core/` (paths, JSON, the warehouse), `storage/` (raw store, R2, warehouse backup), `publish/` (releases, restore, retention, catalogue), `validation/` (raw contracts, payload checks, the dq gate, delivery freshness), plus the Workers AI client, EU legal-act parsing, SFS chunking, the job-ad vocabulary, roles and redaction |
| `schemas/` | The contracts of the delivered files (`delivery/*.json`, JSON Schema) and where the other contracts live ([schemas/README.md](schemas/README.md)) |
| `configs/` | Delivery group specs, the Allegora law selection and eval questions ([configs/README.md](configs/README.md)) |
| `seeds/`, `macros/`, `tests/` | dbt seeds, macros and data tests; the pipeline test (`python -m pytest platform/tests -q`) |

## Running it

Every subject runs through one command, locally and in GitHub Actions. What it does, the
schedule of each subject and what is still manual are in [docs/platform/pipeline.md](../docs/platform/pipeline.md).

```powershell
python platform/orchestration/pipeline.py list             # every subject
python platform/orchestration/pipeline.py run market       # fetch, build, test, export
python -m pytest platform/tests -q
```

The warehouse lives in `warehouse/` and is gitignored: `raw/` for bronze,
`portfolio.duckdb` for silver and gold.

## Subjects

`python platform/orchestration/pipeline.py list` prints the five subjects.

| Subject | Sources | Models | Documentation |
|---|---|---|---|
| Job search (`job_assistant`) | JobTech JobSearch and JobStream, JobAd Links, JobTech's archives | `*/job_assistant` | [docs/products/jobs/job-assistant.md](../docs/products/jobs/job-assistant.md) |
| Job market (`market`) | JobTech, every archive from 2020 and the daily stream | `*/market` | [docs/products/jobs/job-market.md](../docs/products/jobs/job-market.md) |
| IT job report (`jobs_analysis`) | JobTech's archives | `*/jobs` | `bronze/jobtech/` |
| Statute book (`sfs`) | Riksdagen's SFS | `*/sfs` | [docs/products/allegora/workers-ai.md](../docs/products/allegora/workers-ai.md) |
| EU AI Act (`ai_act`) | EU Publications Office (Cellar / EUR-Lex), European Commission | `*/eu_ai_act`, `seeds/eu_ai_act` | [docs/products/ai-act/ai-act.md](../docs/products/ai-act/ai-act.md) |

## Adding a source

The shape is the same for any source:

1. **Ingest.** `bronze/<source>/` fetches to `warehouse/raw/<source>/` and records, per
   file, the URL, the fetch date and a SHA-256. Nothing downstream may read anything that
   is not recorded there.
2. **Bronze.** A `sources.yml` and a `stg_<source>.sql` under `bronze/<subject>/`,
   one row per source record, typed and nothing else.
3. **Silver.** Conform it under `silver/<subject>/`: normalise identifiers, apply crosswalks.
4. **Gold.** The marts a reader actually wants, under `gold/<subject>/` with their export.
5. **Deliver.** Classify each mart: needed for first paint → JSON; filtered interactively →
   Parquet; long free text read one document at a time → shard. Give the files to a group in
   `configs/delivery/`, its contract to `schemas/delivery/`, and add the subject to
   `orchestration/pipeline.yml`.
6. **Test.** Schema tests in dbt. Reserve a Python check for the things dbt cannot express:
   provenance hashes, reconciliation against a published total, delivery verification.

Step 1 is the only part that needs new Python. Everything from step 2 on is SQL and YAML.

## The rule that matters

No value is ever invented. Every row that fills a gap carries `fill_method`, `source_url`,
`source_hash` and `review_status`. Imputation, interpolation, inferring one party's figure
from another, and any number produced by a language model are all forbidden. A model may
locate a table in a PDF; it may never read the value out of it.
