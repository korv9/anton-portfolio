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
| `orchestration/` | `pipeline.yml` (the subjects) and `pipeline.py` (the one command that runs them), freshness and ingest status ([pipeline.md](../docs/platform/pipeline.md)) |
| `bronze/` | Fetching and staging. `jobtech/`: JobTech's archives, stream and search. `job_assistant/`: the ad store (`ads.py`), JobAd Links (`links.py`), the year of archive ads (`history.py`), career boards (`ats.py`, `ats_discover.py`), JSearch (`jsearch.py`), TED contract awards (`ted.py`, `ted_results.py`), the SCB register (`register.py`), annual reports (`annual_reports.py`), varsel (`varsel.py`) and Bolagsverket (`companies.py`). `sfs/`, `eu_ai_act/`: the laws behind Allegora (SFS from Riksdagen, AI Act Official Journal `32024R1689` from Cellar). Each with its `sources.yml` and `stg_*` models |
| `silver/` | Conformed and enriched. `int_*` models (including `eu_ai_act/` and `sfs/` paragraph parsers for Allegora), and for the job search `features.py`, `names.py`, `industry.py`, `skill_candidates.py` and employer/link silver models |
| `gold/` | What readers get. The marts, and the exports that write the delivered files from them: `job_assistant/` (`export.py`, `export_texts.py`, `signals.py`, `organisations.py`, `places.py`), `jobs/` (`export_job_history.py`, `rising_terms.py`, `export_employer_top.py`), `market/` (`export_market.py`), and `allegora/` (the law corpora, the search index and service, the evals) |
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
| Job search (`job_assistant`) | JobTech JobSearch, JobStream, JobAd Links and archives, SCB register, Bolagsverket annual reports, varsel, ATS career boards, TED awards, JSearch | `*/job_assistant` | [docs/products/jobs/job-assistant.md](../docs/products/jobs/job-assistant.md) |
| Job market (`market`) | JobTech, every archive from 2020 and the daily stream | `*/market` | [docs/products/jobs/job-market.md](../docs/products/jobs/job-market.md) |
| IT job report (`jobs_analysis`) | JobTech's archives | `*/jobs` | [docs/products/jobs/job-assistant.md#market-view](../docs/products/jobs/job-assistant.md#market-view) |
| Statute book (`sfs`) | Riksdagen's SFS | `*/sfs` | [docs/products/allegora/workers-ai.md](../docs/products/allegora/workers-ai.md) |
| EU AI Act (`ai_act`) | EU Publications Office (Cellar, OJ `32024R1689` for Allegora) | `bronze/eu_ai_act`, `silver/eu_ai_act` | [docs/products/ai-act/ai-act.md](../docs/products/ai-act/ai-act.md) |

## Adding a source

The shape is the same for any source:

1. **Ingest.** `bronze/<source>/` fetches to `warehouse/raw/<source>/` and records, per
   file, the URL, the fetch date and a SHA-256. Nothing downstream may read anything that
   is not recorded there.
2. **Bronze.** A `sources.yml` and a `stg_<source>.sql` under `bronze/<subject>/`,
   one row per source record, typed and nothing else.
3. **Silver.** Conform it under `silver/<subject>/`: normalise identifiers, apply crosswalks.
4. **Gold.** The marts a reader actually wants, under `gold/<subject>/` with their export.
5. **Deliver.** Export marts as JSON (keeping large texts or verification maps in separate or
   sharded files instead of first-paint JSON). Give the files to a group in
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
