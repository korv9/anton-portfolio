# Pipeline

How a subject gets from its source to the site, and what runs it. This is the only document
that describes orchestration. The definitions themselves are in two files:

- `platform/pipeline.yml`, the registry: one entry per subject with its steps, dbt selectors,
  raw paths, schedule and delivery group.
- `platform/pipeline.py`, the command that reads it. npm scripts, local runs and GitHub Actions
  all call this command.

![From source to site](pipeline-flow.svg)

A subject is fetched to `warehouse/raw`, built and tested by dbt into
`platform/target/<subject>`, passed through an ML stage if it has one, and exported to
`frontend/public/data`. Its delivery group is then checked and published as a versioned
release in R2 (`src/portfolio/publish/release.py`, specs in `configs/delivery/`). Each release's
group manifest records the dbt results of the group's subjects and its file row counts under
`dq` and `reconcile`; a blocking dbt result or a large row drop stops the upload
([r2-delivery-contract.md](r2-delivery-contract.md)). The site reads these releases and nothing
else; no data is in Git ([storage-and-serving.md](storage-and-serving.md)). Every data workflow
restores the active releases into `frontend/public/data` before it runs (`.github/actions/data-setup`).

## Running a subject locally

```sh
python platform/pipeline.py list                      # every subject: group, schedule, SLA, write modes
python platform/pipeline.py run welfare               # fetch, build, test, export
python platform/pipeline.py run welfare --only dbt    # one phase: ingest, dbt, ml, export, publish
python platform/pipeline.py run symbolic --only dbt:1 # the first dbt step of a subject that has two
python platform/pipeline.py run --all --dry-run       # print every command, check the files exist
python platform/pipeline.py check                     # the four data contracts
python platform/pipeline.py pull welfare              # its raw and feature files from R2
```

The old npm names still work and are one-line aliases: `npm run welfare`, `npm run
parliament:build`, `npm run symbolic:silver`, `npm run concepts`, `npm run data:check`.

Options for `run`:

| Option | Effect |
|---|---|
| `--only a,b` | Only these phases. `dbt:2` picks the second dbt step |
| `--full-refresh` | Sets `PORTFOLIO_FULL_REFRESH=1`: refetch history as well as current data |
| `--ml missing` | Default. Run an ML stage only when its stored output is absent |
| `--ml stale` | Also run it when its inputs changed since the stored run |
| `--ml always` | Rerun every ML stage |
| `--dry-run` | Print the commands; fail if a script, spec or dbt path they name is missing |

Rules the command keeps:

- Each subject builds into its own `platform/target/<subject>`, so one subject's test results
  are never read as another's.
- An export runs only after the subject's ingest, dbt and ML steps all came through and its dbt
  tests passed.
- One failed subject does not stop the others. A subject that `needs` a failed one is skipped.
  The exit code is non-zero if anything failed.
- A group is published once, and only when every subject in it succeeded in the same run. This
  holds for `--only publish` too: name every non-manual subject of the group, or the group is
  skipped and the run fails with `publish <group>: <subjects> not in this run`.
- Publishing changes the active release in R2. Locally it runs only with `--only publish`, and
  needs the R2 credentials in the environment. In Actions it is part of a normal run.

Two gates in `src/portfolio/publish/dq_gate.py` run before the upload:

- dbt results. A failing node blocks. When some of a group's subjects have results and another
  non-manual one has none, that also blocks. When none has results, for example in
  `ops-publish-r2.yml` from a fresh checkout, the manifest records `not_run` and the release goes on.
- Row counts. A file of at least 100 rows in the active release may lose at most 30 % per release,
  and a file that is gone counts as zero. To let an intended drop through, name its logical paths,
  comma-separated, in `PORTFOLIO_ALLOW_ROW_DROP`; the manifest records it under `reconcile.drops`.
  Only top-level arrays, `rows`, `data` or `items` arrays and Parquet files are counted, so the
  news feed and the Workers AI passage lists (`items`) are covered. `jobs/market.json` and the
  job-assistant files are objects without those keys, and the `diva` and `jobs-analysis` points
  files change path every run, so the gate cannot fire for them; their own validators are the
  check.

`pull` and `push` need the R2 credentials too. `push` deletes remote raw files that are gone
locally only for subjects marked `prune: true` (welfare, parliament, taxes, sweden). Pull and push
record each stored file's SHA-256 in `warehouse/.<tree>-pulled.json` (git-ignored). When a stored
file changed in the bucket after this machine last pulled it, push skips a local copy that is
unchanged since that pull and refuses one that changed: the other files are uploaded and the push
exits non-zero, naming the conflicting keys. Files never pulled on this machine are uploaded as
before, so the last writer wins for them. Folders listed in `LOCAL_ONLY` in
`src/portfolio/storage/warehouse_store.py` are never pushed (see
[storage-and-serving.md](storage-and-serving.md)).

## Medallion layers

Each layer has one job, and a model belongs to the layer whose job it does.

- Bronze (`models/bronze`, `stg_*`) reads one source as it is: one row per source record,
  every column typed and named, the file or archive it came from kept as a column. It parses but
  does not decide anything. Deduplication, label mapping, period rules and joins belong in silver.
- Silver (`models/silver`, `int_*`) holds the business entities and events, one model per
  entity at a declared grain, for example an ad count per month and occupation group, or a
  party's vote in a roll call. It deduplicates, applies the source's rules, conforms codes and
  labels, and joins sources that describe the same thing. Every silver model has a test on its
  grain. A rule used by several models is written once, as a silver model or a macro
  (`macros/market.sql` is one).
- Gold (`models/gold`, `dim_*`, `fct_*`, `mart_*`) shapes silver for a product: dimensions,
  facts and the marts the exports read. Gold reads silver, seeds and other gold, never bronze.

Gold models that still read bronze are listed in `platform/architecture/gold_reads_bronze.txt`.
`platform/tests/architecture/test_medallion_layers.py` fails on a new one, and on a listed read
that no longer exists, so the list only shrinks. A move into silver changes no gold output: build
the subject before and after, and compare every gold table (`except all` in both directions).

## Subjects

Times are UTC. Only what changes on a clock runs on one: the jobs (market daily, the job
assistant hourly), news daily, and the public statistics of welfare, parliament and taxes monthly,
as their sources publish monthly or quarterly. Every other subject runs **on demand**: by hand
with `run-subject.yml` (Actions → Run subjects → the subject names), which also builds what each
subject `needs`, or in a full rebuild with `build-warehouse.yml`, which has no schedule and is run
after a dependency upgrade or to recover the stored warehouse.

Every data workflow first restores the active releases into `frontend/public/data`
(`src/portfolio/publish/restore.py`, public reads checked against the release manifests). The
run's exports overwrite only their own files, so a group publishes when the subjects of the run
came through, with its other subjects' files as they were. The politics document shards are
their own group, `politics-archive` (~900 MB), restored and republished only by the manual
`politics_archive` subject, so a baseline release no longer copies them.

| Subject | Workflow | Schedule | Command | Group | Automatic |
|---|---|---|---|---|---|
| welfare | `refresh-welfare.yml` | monthly, the 2nd, 04:37 | `run welfare` | public-data | yes |
| parliament | `refresh-welfare.yml` | monthly, the 2nd, 04:37 | `run parliament` | public-data | yes |
| taxes | `refresh-welfare.yml` | monthly, the 2nd, 04:37 | `run taxes` | public-data | yes |
| market | `refresh-jobs.yml` | daily 04:23 | `run market` | jobs | yes |
| news | `refresh-news.yml` | daily 05:17 | `run news` | news | yes |
| politics | `run-subject.yml` | on demand | `run politics` | baseline | one click |
| ai_act | `run-subject.yml` | on demand | `run ai_act` | baseline | one click |
| sfs | `run-subject.yml` | on demand | `run sfs` | baseline | one click |
| ai_politics | `run-subject.yml` | on demand | `run ai_politics` | baseline | one click |
| symbolic | `run-subject.yml` | on demand | `run symbolic` | baseline | one click |
| philosophy | `run-subject.yml` | on demand | `run philosophy` | baseline | one click |
| job_ai_governance | `run-subject.yml` | on demand | `run job_ai_governance` | baseline | one click |
| concepts | `run-subject.yml` | on demand | `run concepts` | baseline | one click |
| cross_domain | `run-subject.yml` | on demand | `run cross_domain` | baseline | one click |
| philosophy_moral | `run-subject.yml` | on demand | `run philosophy_moral` | baseline | one click |
| sweden | `run-subject.yml` | on demand | `run sweden` | sweden | one click |
| sweden_language | `run-subject.yml` | on demand | `run sweden_language` | sweden | one click |
| sweden_futures | `run-subject.yml` | on demand | `run sweden_futures` | sweden | one click |
| clusters | `run-subject.yml` | on demand | `run clusters` | sweden | one click |
| quality | `run-subject.yml` | on demand | `run quality` | baseline | one click |
| ai_act_diffusion | none | by hand | `run ai_act_diffusion` | baseline | no |
| jobs_analysis | `refresh-job-analysis.yml` | by hand | `run jobs_analysis` | jobs-analysis | one click |
| legacy | none | by hand | `run legacy` | baseline | no |
| job_assistant | `refresh-job-assistant.yml` | hourly at :07 | `run job_assistant` | job-assistant | yes |
| politics_check | `ci.yml` | every push | `run politics_check` | none | yes, checks only |
| politics_archive | `run-subject.yml` | by hand | `run politics_archive` | politics-archive | one click |

A full rebuild also rebuilds the scheduled subjects, so it stores one complete warehouse in R2
(`warehouse/portfolio.duckdb.gz`, `warehouse/raw/`, `warehouse/features/`).

## What the workflows add

Each workflow checks out the repository, calls `.github/actions/data-setup` and then names
subjects. The shared setup checks the four R2 credentials, installs Python and
`platform/requirements.txt`, optionally the ML dependencies, and restores the stored raw files
(`pipeline.py pull`). Nine data workflows share the concurrency group `data-refresh`, so
two of them never write the same raw manifests or R2 keys at once. `queue: max` lets the runs
waiting for it start in order; by default GitHub keeps only the newest pending run and cancels
the others. Each except `export-proof.yml` ends with an `alert` job (`.github/actions/failure-issue`): a failed or
timed-out run opens an issue labelled `data-pipeline-failure`, or comments on the open one, and
the next successful run closes it. A raw prune (`prune: true`) stops without deleting when more
than 5 % of a folder's stored files, or a folder without its local fetch log, would go;
`PRUNE_MAX_DELETE_PCT` raises the limit for an intentional cleanup.

What stays in YAML is the handling of failure, which differs per workflow:

- `refresh-jobs.yml`, `refresh-news.yml` and `refresh-job-assistant.yml` call
  `.github/workflows/data-subject.yml` with
  their subjects and keep only their schedule and lock. The called job restores the subjects'
  raw files, builds and exports them, stores the raw files whatever the build did, and
  publishes only if every subject came through.
- `refresh-welfare.yml` runs welfare, parliament and taxes as three steps and pushes raw
  checkpoints after each, so a timeout in one source does not lose what the others fetched.
  The group is published only if all three succeeded.
- `refresh-jobs.yml` stores the counts and the stream in R2 before it validates and
  publishes, so the next run starts from them even if validation fails.
- `refresh-news.yml` installs the optional summary SDK when `ANTHROPIC_API_KEY` is set. The
  subject tolerates exit code 2 from the summary step and publishes the headlines alone.
- `build-warehouse.yml` fetches in parallel lanes first (`python platform/pipeline_lanes.py`
  prints the matrix with only PyYAML installed). Each lane is one job for the subjects that write the same raw
  sources. Its ingest step stops before the job's timeout, and the lane then pushes its raw and
  feature files whatever happened, so a stalled source stops only its own lane and the next run
  resumes from what was stored. The build job then builds every subject from the stored files
  (`run --all --ingest-results tmp/lanes`). A subject whose lane failed or left no outcome
  is built from the stored raw files (see "A source that fails" below). news and quality have no lane and ingest in the build job. The build stores
  the warehouse only if every subject built, then exports and publishes each group whose
  subjects all came through. The quality
  subject ends with the structural gate, after the store. Last, `src/portfolio/publish/retention.py`
  plans the deletion of superseded releases, and deletes them only when the repository
  variable `RETENTION_APPLY` is `true` (docs/platform/r2-delivery-contract.md).
- A source that fails: when a subject's ingest fails (an HTML error page, a timeout, a
  lane that was cancelled), the subject is built from the raw files that earlier runs stored
  and validated. Its dependants still run, and its group still publishes. The run prints a
  `::warning::` and lists the subject under "Built from stored raw files"; the ingestion status
  records the error, and the group's `sla.fresh_within` raises the stale-data alarm if the
  source stays down. The run fails only when a subject does not build (dbt tests, an export, a
  publish), or when raw files differ from their fetch log: data that is not what was fetched
  is never built on.
- `ops-publish-r2.yml` is the bootstrap: it stages every group and activates them together. It
  is not a subject and is run by hand.
- `heavy-compute.yml` runs model fits and clustering sweeps that need more memory than a
  laptop, by hand and only from `main`. It is not a subject and publishes nothing. It pulls one
  features folder from the warehouse store, runs the chosen job (`futures-topics`, or `module`
  for `python -m <args>`) and pushes the folder back, after a failure too, so a stopped run
  resumes from its checkpoints. Its lock is per job, not `data-refresh`; do not start it while
  `build-warehouse.yml` runs, since that run pushes back the copy of the features it pulled.

After a subject's ingest steps, successful or not, `pipeline.py` records the outcome in
`status/ingestion.json` (`platform/publish/ingest_status.py`): the error if any, the GitHub
run, and per raw source the last fetch, the last content change, files, size and this run's
fetches, changes and failed requests, read from `raw/<source>/_manifest.jsonl`. In Actions the
file is merged into an uncached copy in R2 outside every release; locally it is written to
`frontend/public/data/status/` (git-ignored). The feed's freshness labels (`frontend/src/meaning/freshness.ts`) and pipeline post (`frontend/src/meaning/posts/how-pipeline.tsx`) read it. The sources
are the first segments of a subject's `raw` paths; a subject whose fetch log is kept outside
R2 lists it under `sources` (news).

Each fetch-log line carries its lineage:
- `fetched_at` says when the file was ingested and `content_changed_at` when its bytes last changed.
- `source_modified_at` and `etag` say what the server reported about its own copy.
- `run_id` and `subject` say which run and subject fetched it.

A refetch of a file the server tagged asks whether it changed (`If-None-Match`, `If-Modified-Since`). A 304 is logged with `not_modified` and downloads nothing.

An answer is checked before it replaces the stored copy (`src/portfolio/storage/rawstore_validate.py`):
- its format, by suffix;
- no HTML error page;
- not a fraction of the stored size.

Every stored payload is then read with the bronze reader of its path, the source table's
`external_location` (`src/portfolio/storage/raw_contract.py`). A payload that reader cannot read
is not written, and the stored copy is kept. The log line names the tables that read the file
(`contract`). A reader with `columns =` checks the declared types; the readers listed in
`INFERRED` still guess theirs from the data. The build uploads a `raw-schemas` report with
the columns each of them finds now, and the logged paths no bronze table reads.

After a subject's ingest, a file written in the run whose bytes differ from its own log line fails the subject. `stg_raw_fetch_log` (quality) reads every source's log into the warehouse.

After the ingest, the build prints a sensor table per subject from the fetch logs, for its own run
(`run_id`): files whose bytes changed, files the server answered 304 for, files refetched
unchanged, and failed requests. The table also goes to the step summary
(`platform/pipeline_quality.py`). Nothing is skipped on it. The warehouse is rebuilt from the raw
files every run, so every dbt test runs against every subject each time, and a release whose files
are unchanged uploads nothing (`portfolio.publish.release`).

Every dbt step writes its test results, passed or failed, to
`features/quality/dq_results/<subject>/<run>-<attempt>-<step>.jsonl`, stored with the feature files.
`stg_dq_results` (quality) reads that history into the warehouse: one row per test per run.

Each subject declares `sla: {fresh_within: ...}` and, per layer it writes, the `write` mode its
code uses (header of `platform/pipeline.yml`; `platform/tests/architecture/test_pipeline_spec.py`
checks both against the code). Every hour `data-heartbeat.yml` (`platform/publish/heartbeat.py`)
reads the published `status/ingestion.json` and `manifests/current.json`. It compares each
subject's last successful ingestion, if it has ingest steps, and the `published_at` of its group's
active release with its SLA: past either, one issue labelled `data-freshness` opens or is updated,
and it closes when all are fresh again. A subject that only builds is checked through its release,
and one that ingests but no longer publishes is caught. A release with unchanged bytes keeps its
publication time, so a group whose data did not change within the SLA reads as stale. The
heartbeat measures R2 releases, but the site reads the JSON committed in Git for every group
except `job-assistant`, so a fresh release can read healthy while the page shows older data. A subject
with `fresh_within: none` is never checked.
dbt source freshness on the fetch logs warns at the same age and never fails a run.

## What a run refetches

The daily runs restore the stored raw files first and fetch only what can have changed. The
rules are in `src/portfolio/storage/rawstore.py` and in each source's ingest script.

| Source | Every run | Reused until |
|---|---|---|
| SCB and Folkhälsomyndigheten (PxWeb) | Metadata, and periods from the last two calendar years | Older periods for 90 days, if URL, body, headers and hash match |
| OECD, Försäkringskassan's large tables | Försäkringskassan's metadata | Verified answers for 7 days, so current observations from these two can lag by up to a week |
| ESS | The portal's study and file versions | The same file version and variable selection for 90 days |
| Kolada | Metadata and the block that holds the current years | Complete older blocks for 90 days |
| Skatteverket and HUT | Municipal rates, current amounts, this year's withholding tables | Complete older years and HUT 2021 for 90 days |
| Riksdagen | The two latest sessions | Complete older sessions for 90 days |

A paged year or list is reused only when it has a completion record and every file it names
has the right hash. Starting an update removes the old completion record, so an interrupted
fetch never counts as complete history. `--full-refresh` ignores every age limit.

`refresh-welfare.yml` allows 240 minutes for the job, and 70, 90 and 60 minutes for welfare,
parliament and taxes.

## ML stages

Five subjects have one: ai_politics (similarity to the Act), symbolic, philosophy, concepts and
clusters. The clusters stages have no staleness check: each is skipped when its `marker` exists,
unless `--ml always` is given. Each of the other four hashes what it is about to embed and records the hash in its `run.json`
(`platform/nlp/text/staleness.py`). With `--ml stale` the stage runs with `--if-stale` and does
nothing when the hash is unchanged. `build-warehouse.yml` takes the mode as its `ml` input,
`missing` by default.

A `run.json` written before the stages recorded a hash counts as stale, so the first `stale`
run recomputes ai_politics, philosophy and concepts once.

## Still manual

| What | Why |
|---|---|
| `platform/legacy/build_politics.py` | Needs three local sources (`--parliament`, `--allegoria`, `--local-corpus`); one is in no repository |
| `run legacy` (`npm run data:build`) | The builders not yet moved into dbt (`build_gold.py`, `build_products.py`, `build_speech_browser.py`); run when their inputs change |
| `run diva`, `run jobs_analysis` | Hours of harvesting or archive imports; started from the Actions tab |
| `symbolic:research`, `symbolic:clean`, `symbolic:experiments`, `symbolic:validity`, `symbolic:review` | Research steps that end in a human review of clusters |
| `politics:parties`, `politics:debates`, `data:upload` | Single scripts over local legacy outputs; `upload.py` is the unversioned uploader that preceded `release.py` |
| `ops-publish-r2.yml` | First activation of a bucket, or a full re-stage |

`platform/ingest/jobtech/run_history_pipeline.py` keeps its own dbt build: it imports every
archive JobTech has published from 2020 (yearly, and quarterly for the current year), then the
JobStream answers the market subject stored after the last archive, and passes the covered months
to dbt as vars. The registry calls it as the jobs_analysis ingest step. On `main` the workflow
restores the market subject's raw files first; a branch-mode run has no R2 credentials, so its
data ends with the last archive.

## Secrets and variables

All in the `anton-portfolio` environment, except where noted. The callers of
`data-subject.yml` (jobs, news and job assistant) pass `secrets: inherit`: only the called job enters the environment, so the
caller cannot name its secrets. The called job hands `SCB_API_KEY` and `ANTHROPIC_API_KEY` to
the build only when the caller asks for them (`scb-key`, `summary`, `workers-ai`).

| Workflow | Secrets | Variables |
|---|---|---|
| `refresh-welfare.yml`, `refresh-jobs.yml`, `refresh-job-analysis.yml`, `build-warehouse.yml`, `ops-publish-r2.yml`, `heavy-compute.yml` | `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` (or `R2_SECRET_ACCESS_KEY_ID`), `R2_BUCKET` | `R2_PUBLIC_BASE` |
| `refresh-news.yml` | the four above, and optionally `ANTHROPIC_API_KEY` | `R2_PUBLIC_BASE` |
| `refresh-job-assistant.yml` | the four above, `JOB_ASSIST_TOKEN`, `CLOUDFLARE_AI_TOKEN` or `CLOUDFLARE_API_TOKEN`, and `CLOUDFLARE_ACCOUNT_ID` (or a variable of that name) | `R2_PUBLIC_BASE` |
| `ci.yml` | repository secrets `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`, all optional | none |

`R2_PUBLIC_BASE` is `https://data.antonernstsson.com/`. Unset, the catalogue falls back to the
bucket's `r2.dev` address.

## Adding a subject

1. Add its entry to `platform/pipeline.yml`: steps in order, `group`, `schedule`, `sla`, `write`,
   and `raw` or `features` if it stores files in R2. A subject that fetches gets a `lane`: its
   own name, or the lane of the subjects that write the same raw source
   (`test_pipeline_lanes.py` fails if two lanes write one source).
2. Fetch through `src/portfolio/storage/rawstore.py` (`fetch` or `store`). That gives the fetch
   log with lineage, the refetch only of what changed, the answer checks and the hash check.
3. Give its files to a group in `configs/delivery/`, or leave them to `baseline`.
4. `python platform/pipeline.py run <subject> --with-needs --dry-run`, then run it: Actions →
   Run subjects, with its name. Nothing else is rebuilt.

No workflow changes: `schedule: on demand` with `sla: {fresh_within: 90d}`, and a full rebuild
picks it up too. A subject that must refresh on a clock gets a cron in a refresh workflow.

What then protects it, without more code:
- A source that stalls stops only its lane, and what the lane fetched is stored.
- A source that fails leaves the subject on its stored raw files, with a warning, and the SLA
  alarm fires if it lasts.
- Its dbt tests stop its export and its group's publication, and they join the DQ history.
- The release gate and the reconciliation against the active release run before any upload.

## Formation seeds

The parliament subject verifies source-backed formation seeds with
`platform/ingest/riksdagen/formation_ingest.py` before dbt. The workspace export that read
them (`parliament/workspace/*`) was removed on 2026-10-22 because no page read it.
