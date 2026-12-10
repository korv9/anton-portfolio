# Pipeline

How a subject gets from its source to the site, and what runs it. The definitions are in two
files:

- `platform/orchestration/pipeline.yml`, the registry: one entry per subject with its steps, dbt selectors,
  raw paths, schedule and delivery group, and the publish commands per group.
- `platform/orchestration/pipeline.py`, the command that reads it. npm scripts, local runs and GitHub
  Actions all call this command.

A subject is fetched to `warehouse/raw`, built and tested by dbt into
`platform/target/<subject>`, and exported to `frontend/public/data`. Its delivery group is then
checked and published as a versioned release in R2 (`platform/helpers/publish/release.py`, specs in
`platform/configs/delivery/`). Each release's group manifest records the dbt results of the group's
subjects and its file row counts under `dq` and `reconcile`; a blocking dbt result or a large row
drop stops the upload ([r2-delivery-contract.md](r2-delivery-contract.md)). The site reads these
releases and nothing else; no data is in Git ([storage-and-serving.md](storage-and-serving.md)).
Every data workflow restores the active releases into `frontend/public/data` before it runs
(`.github/actions/data-setup`).

## Running a subject locally

```sh
python platform/orchestration/pipeline.py list                         # every subject: group, schedule, SLA, write modes
python platform/orchestration/pipeline.py run market                   # fetch, build, test, export
python platform/orchestration/pipeline.py run market --only dbt        # one phase: ingest, dbt, export, publish
python platform/orchestration/pipeline.py run job_assistant --only ingest:1   # the first ingest step
python platform/orchestration/pipeline.py run --all --dry-run          # print every command, check the files exist
python platform/orchestration/pipeline.py pull market                  # its raw and feature files from R2
```

Options for `run`:

| Option | Effect |
|---|---|
| `--only a,b` | Only these phases. `dbt:2` picks the second dbt step |
| `--full-refresh` | Sets `PORTFOLIO_FULL_REFRESH=1`: refetch history as well as current data |
| `--with-needs` | Also build every subject the named ones `need` |
| `--dry-run` | Print the commands; fail if a script, spec or dbt path they name is missing |

Rules the command keeps:

- Each subject builds into its own `platform/target/<subject>`, so one subject's test results
  are never read as another's.
- An export runs only after the subject's ingest and dbt steps came through and its dbt tests
  passed.
- One failed subject does not stop the others. A subject that `needs` a failed one is skipped.
  The exit code is non-zero if anything failed.
- A group is published once, and only when every subject in it succeeded in the same run.
- Publishing changes the active release in R2. Locally it runs only with `--only publish` and
  the R2 credentials in the environment.
- A step's `secrets` reach that step's command and no other step of the subject.

Two gates in `platform/helpers/validation/dq_gate.py` run before the upload:

- dbt results. A failing node blocks. When some of a group's subjects have results and another
  non-manual one has none, that also blocks.
- Row counts. A file of at least 100 rows in the active release may lose at most 30 % per
  release, and a file that is gone counts as zero. To let an intended drop through, name its
  logical paths, comma-separated, in `PORTFOLIO_ALLOW_ROW_DROP`; the manifest records it under
  `reconcile.drops`. Only top-level arrays, `rows`, `data` or `items` arrays and Parquet files
  are counted; the job-search files are objects, so their own `--check` validators are the gate.

`pull` and `push` need the R2 credentials too. Pull and push record each stored file's SHA-256
in `warehouse/.<tree>-pulled.json` (git-ignored). When a stored file changed in the bucket after
this machine last pulled it, push refuses a local copy that also changed and names the key.
Folders listed in `LOCAL_ONLY` in `platform/helpers/storage/warehouse_store.py` are never pushed.
Incremental checkpoints (`warehouse/raw/_state/checkpoints.json`), append-only source run logs
(`warehouse/raw/_state/source_runs.jsonl`), full-organisation ATS discovery state
(`warehouse/raw/_state/ats_discover_state.json`) and per-board HTTP conditional polling state
(`warehouse/raw/_state/board_state.json` for `ETag` / `If-Modified-Since` → `304 Not Modified`) are
synced with R2 under `_state`. `ats.py` runs with `--max-boards 3000 --max-orgs ${ATS_DISCOVER_MAX_ORGS:-50}`: boards are read once a day,
and every hourly run sweeps up to 50 due organisations. A backfill runs `run-subject.yml` for
`job_assistant` with a larger `ats-max-orgs`; `--discover-only --max-orgs N` sweeps without reading boards. Optional budget-gated web discovery
(`platform/bronze/job_assistant/web_discovery.py`) stays disabled unless `WEB_DISCOVERY_PROVIDER` and
`WEB_DISCOVERY_API_KEY` are configured, enforcing per-run and monthly query caps via `checkpoints`.

## Medallion layers

- Bronze (`models/bronze`, `stg_*`) reads one source as it is: one row per source record, every
  column typed and named, the file it came from kept as a column.
- Silver (`models/silver`, `int_*`) holds the entities and events at a declared grain. It
  deduplicates, applies the source's rules and joins sources that describe the same thing. A rule
  used by several models is written once, as a silver model or a macro (`macros/market.sql`).
- Gold (`models/gold`, `dim_*`, `fct_*`, `mart_*`) shapes silver for a product: the marts the
  exports read.

## Subjects

Times are UTC.

| Subject | Workflow | Schedule | Group |
|---|---|---|---|
| `job_assistant` | `refresh-job-assistant.yml` | every hour at :07 | job-assistant |
| `market` | `refresh-jobs.yml` | daily 04:23 | jobs |
| `jobs_analysis` | `refresh-job-analysis.yml` | by hand | jobs-analysis |

The `home` group holds the start page's backdrop. No subject builds it; it is republished from
the restored copy.

`build-warehouse.yml` is the full rebuild, by hand: after a dependency upgrade or to recover the
stored warehouse. It fetches in parallel lanes first (`python platform/orchestration/pipeline_lanes.py`), one
job per set of subjects that write the same raw sources; each lane pushes what it fetched even
when it fails. The build job then builds every subject from the stored files, stores the
warehouse only if every subject built, and publishes each group whose subjects came through.
Last, `platform/helpers/publish/retention.py` plans the deletion of superseded releases and deletes
them only when the repository variable `RETENTION_APPLY` is `true`.

`platform/bronze/jobtech/run_history_pipeline.py` keeps its own dbt build: it imports every
archive JobTech has published from 2020, then the JobStream answers the market subject stored
after the last archive. The registry calls it as the `jobs_analysis` ingest step.

## What the workflows add

Each workflow checks out the repository, calls `.github/actions/data-setup` and names subjects.
The setup checks the four R2 credentials, installs Python and `platform/requirements-ci.lock`,
optionally the NER dependencies (`requirements-ml.lock`), restores the active releases and the
stored raw files. The data workflows share the concurrency group `data-refresh`, so two never
write the same raw manifests or R2 keys at once. A failed or timed-out run opens an issue
labelled `data-pipeline-failure`, or comments on the open one; the next successful run closes it.

- `refresh-jobs.yml` and `refresh-job-assistant.yml` call `data-subject.yml` with their subjects
  and keep only their schedule and lock. The called job builds and exports, stores the raw files
  whatever the build did, and publishes only if every subject came through.
- A source that fails leaves its subject on the raw files earlier runs stored. The run prints a
  `::warning::`, the ingestion status records the error, and the SLA alarm fires if it lasts.
  The run fails only when a subject does not build, or when raw files differ from their fetch log.

After a subject's ingest steps, `pipeline.py` records the outcome in `status/ingestion.json`
(`platform/orchestration/ingest_status.py`): the error if any, the GitHub run, and per raw source the
last fetch, the last content change, files and failed requests.

Each fetch-log line (`raw/<source>/_manifest.jsonl`) carries its lineage: `fetched_at`,
`content_changed_at`, the server's `source_modified_at` and `etag`, and the `run_id` and `subject`
that fetched it. A refetch of a tagged file asks whether it changed (`If-None-Match`,
`If-Modified-Since`); a 304 downloads nothing. An answer is checked before it replaces the stored
copy (`platform/helpers/validation/rawstore_validate.py`): its format, no HTML error page, not a
fraction of the stored size. It is then read with the bronze reader of its path
(`platform/helpers/validation/raw_contract.py`); a payload that reader cannot read is not written.

Every dbt step writes its test results to
`features/quality/dq_results/<subject>/<run>-<attempt>-<step>.jsonl` (`platform/orchestration/pipeline_quality.py`).

Each subject declares `sla: {fresh_within: ...}`. Every hour `data-heartbeat.yml`
(`platform/orchestration/heartbeat.py`) compares each subject's last successful ingestion and the
`published_at` of its group's active release with its SLA; past either, one issue labelled
`data-freshness` opens, and it closes when all are fresh again.

## Secrets and variables

All in the `anton-portfolio` environment. The callers of `data-subject.yml` pass
`secrets: inherit`; a step gets only the secrets its `secrets` list names.

| Workflow | Secrets | Variables |
|---|---|---|
| every data workflow | `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` | `R2_PUBLIC_BASE`, `RETENTION_APPLY` (optional) |
| `refresh-job-assistant.yml` | the four above, `CLOUDFLARE_AI_TOKEN` (optional, preferred over `CLOUDFLARE_API_TOKEN`) or `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` (industry labels), `BOLAGSVERKET_CLIENT_ID` and `BOLAGSVERKET_CLIENT_SECRET` (optional, `companies.py`), `JSEARCH_API_KEY` (optional, `jsearch.py`) | `CLOUDFLARE_ACCOUNT_ID` (optional fallback for `secrets.CLOUDFLARE_ACCOUNT_ID`) |

`R2_PUBLIC_BASE` is `https://data.antonernstsson.com/`.

## Adding a subject

1. Add its entry to `platform/orchestration/pipeline.yml`: steps in order, `group`, `schedule`, `sla`, `write`,
   and `raw` if it stores files in R2. A subject that fetches gets a `lane`.
2. Fetch through `platform/helpers/storage/rawstore.py` (`fetch` or `store`): that gives the fetch
   log, the refetch of only what changed, the answer checks and the hash check.
3. Give its files to a group in `platform/configs/delivery/`.
4. `python platform/orchestration/pipeline.py run <subject> --with-needs --dry-run`, then Actions → Run
   subjects, with its name.
