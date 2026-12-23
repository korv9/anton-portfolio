# Pipeline

How a subject gets from its source to the site, and what runs it. The definitions are in two
files:

- `platform/orchestration/pipeline.yml`, the registry: one entry per subject with its steps, dbt selectors,
  raw paths, schedule and delivery group, and the publish commands per group.
- `platform/orchestration/pipeline.py`, the command that reads it. npm scripts, local runs and GitHub
  Actions all call this command.

A publishing subject fetches into `warehouse/raw`, runs dbt with results in
`platform/target/<subject>`, and exports to `frontend/public/data`. Its delivery group is then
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

The pre-upload gates in `platform/helpers/validation/dq_gate.py` cover these cases.

- A failing dbt node or missing non-manual build result blocks publication. Job search also
  needs a fresh JobStream cursor and a completed export for split workflow publication.
- Row counts. A file of at least 100 rows in the active release may lose at most 30 % per
  release, and a file that is gone counts as zero. To let an intended drop through, name its
  logical paths, comma-separated, in `PORTFOLIO_ALLOW_ROW_DROP`; the manifest records it under
  `reconcile.drops`. The gate covers Parquet, JSON arrays and keyed collections including
  ads, links and texts. Explicit `count_rows` entries also cover small files.

`pull` and `push` need the R2 credentials too. Pull and push record each stored file's SHA-256
in `warehouse/.<tree>-pulled.json` (git-ignored). When a stored file changed in the bucket after
this machine last pulled it, push refuses a local copy that also changed and names the key.
Folders listed in `LOCAL_ONLY` in `platform/helpers/storage/warehouse_store.py` are never pushed.
Incremental checkpoints (`warehouse/raw/_state/checkpoints.json`), append-only source run logs
(`warehouse/raw/_state/source_runs.jsonl`), full-organisation ATS discovery state
(`warehouse/raw/_state/ats_discover_state.json`) and per-board HTTP conditional polling state
(`warehouse/raw/_state/board_state.json` for `ETag` / `If-Modified-Since` → `304 Not Modified`) are
synced with R2 under `_state`. Polling has a ceiling of 3,000 boards and pauses to save
progress. Discovery runs separately with `--discover-only`, normally up to 50 organisations.
Use `run-subject.yml` for `job_enrichment` with `ats-max-orgs` for catch-up. Budget-gated
web discovery stays disabled unless `WEB_DISCOVERY_PROVIDER` and
`WEB_DISCOVERY_API_KEY` are configured. Checkpoints track per-run and monthly limits.

## Medallion layers

- Bronze (`bronze/`, `stg_*`) reads one source as it is: one row per source record, every
  column typed and named, the file it came from kept as a column.
- Silver (`silver/`, `int_*`) holds the entities and events at a declared grain. It
  deduplicates, applies the source's rules and joins sources that describe the same thing. A rule
  used by several models is written once, as a silver model or a macro (`macros/market.sql`).
- Gold (`gold/`, `dim_*`, `fact_*`, `bridge_*`, `mart_*`) shapes silver for a product: the marts the
  exports read.

## Subjects

Times are UTC.

| Subject | Workflow | Schedule | Group |
|---|---|---|---|
| `job_assistant` | `refresh-job-assistant.yml` | every four hours at :07 | job-assistant |
| `job_enrichment` | `refresh-job-enrichment.yml` | 00:37, 06:37, 12:37, 18:37 | raw only |
| `market` | `run-subject.yml` | on demand | jobs |
| `jobs_analysis` | `run-subject.yml` | manual | jobs-analysis |

The `home` group holds the start page's backdrop. No subject builds it; it is republished from
the restored copy.

`build-warehouse.yml` is the full rebuild, run manually after a dependency upgrade or for
warehouse recovery. Parallel ingestion lanes use one job per set of subjects that write the same raw sources. Both job subjects use one lane.
A failed lane cannot certify its inputs. A failed warehouse upload blocks publication.
Routine release retention runs after enrichment with a four-minute limit. It plans deletions
by default. Keep `RETENTION_APPLY` off during rollout.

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

- Core owns the JobStream cursor, ad state, redaction, dbt, features, exports and job release.
  Both job workflows set a 360-minute outer timeout. Ingestion shares 16 minutes
  on a monotonic clock. Stream has 480 seconds including bootstrap. An initial complete search
  is mandatory. Daily reconciliation can use 360 seconds with 240 seconds reserved for redaction.
  Redaction gets up to 360 seconds. These limits overlap. Setup and storage still use job time.
- Enrichment has a 360-minute GitHub Actions job ceiling (`timeout-minutes: 360`) and a 240-minute
  `ingest_timeout` in `pipeline.yml` (reserving 20+ minutes for R2 persistence, validation, and run
  history; lane matrices in `pipeline_lanes.py` clamp `job_timeout <= 360`). Commands have
  individual limits in `pipeline.yml`, propagated via `PORTFOLIO_STEP_TIMEOUT_SECONDS`. ATS polling
  gets up to 45 minutes (`2700s`, checkpointing cleanly 90s early). Annual reports run last with a
  40-minute processing budget (`--seconds 2400`, outer `2700s`), 15-minute per-file transfer
  deadline (`--transfer-seconds 900`), 2.0 GB transfer cap, and up to 12 archives per run while
  keeping socket connect/read inactivity timeouts strictly bounded (`5s` / `15s`) and at most one
  transient retry. Partial reads and listing bytes consume the byte budget. Alternate recent and
  older archives, skip failed versions for a day and commit figures and ETag together only after
  validation. API spending caps (e.g., Tavily 400 queries/month) remain independent of execution
  time limits.
- Core pulls selected external inputs through `read_raw`. Both subjects restore and write
  `job_assistant` and `_state`, so all writers queue on `data-refresh` even for manual runs.
  Enrichment can delay a start but never runs inside the core job. It publishes no release.
- An optional error records a warning. A missing initial optional snapshot can yield empty
  staging. Older verified data remains usable subject to lifecycle and delivery checks.
  A required failure stops that subject and its dependents. Raw persistence can still run after
  setup. Failed persistence, dbt, export or validation prevents the workflow from publishing.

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

### Freshness and recovery

The hourly heartbeat checks the last successful ingestion and active publication for each
configured SLA. For jobs it verifies the manifest and status bytes and checks the Stockholm
JobStream cursor as a third clock. Any clock beyond eight hours or unreadable evidence fails
the check. Enrichment has a separate 48-hour ingestion objective. Check annual report
`last_success_at` (complete scan), `source_updated_at` (committed data), remaining files and
failed versions separately. A green run can include optional warnings or an unchanged release.
Heartbeat gaps can hide stale products. Compare actual starts with cron slots.

1. Inspect the Actions summary, ingestion status, last good pointer and cursor. Check whether
   publication finished before a timeout. Preserve the active release during diagnosis.
2. On interruption, start in a clean workspace and pull the affected subject again.
   Upload order is payloads, manifests, state and checkpoints. Conditional writes reject
   concurrent changes. A multi-file raw upload can stop partway. Compare recorded hashes
   before replay. Do not copy a later cursor over missing data or force a conflicting upload.
3. For an integrity error, compare the SHA-256 and length of a single GET with its metadata
   and the source manifest. Preserve both versions. If the mismatch persists, stop writers,
   locate a verified backup and review a repair separately. A fresh LIST alone proves nothing.
4. For a bad release, use the [rollback procedure](r2-delivery-contract.md#bootstrap-and-rollback)
   with a retained approved ID. Check the pointer, restore the group into an empty directory
   and run the heartbeat. Rollback may recover valid but stale data. Resume ingestion afterwards.

### Open incident: Bolagsverket bulk files

**Unresolved. Paused since 2026-12-23 as a temporary mitigation.** `register.py` and
`annual_reports.py` read public files, without a key, from `vardefulla-datamangder.bolagsverket.se`.
GitHub Actions received something other than those files in two runs in a row:

| Run | `register.py` | `annual_reports.py` |
|---|---|---|
| [50841652398](https://github.com/korv9/anton-portfolio/actions/runs/50841652398), 2026-12-21 | Last success | Last success, 12 archives read, 341 remaining |
| [51095007267](https://github.com/korv9/anton-portfolio/actions/runs/51095007267), 2026-12-22 | `BadZipFile` | `ParseError`, 246 bytes received |
| [51198115397](https://github.com/korv9/anton-portfolio/actions/runs/51198115397), 2026-12-22 | `BadZipFile` | `ParseError`, 246 bytes received |

Both URLs returned valid files to a workstation on 2026-12-22. The cause is unconfirmed: the scripts
do not log the body they reject, so a block of the runners' addresses is only a hypothesis. The two
runs read the TED suppliers correctly, so this is separate from the TED lookup bug fixed in `c4234516`.

**Impact.** Stored files are untouched and stay in use, and they age. Industry, legal form and
annual figures are not updated, and 1,777 newly followed employers get none from these sources.

**While paused.** Each run reports both stages as `skipped_disabled` with reason
`upstream_incident`. Sources shows them as disabled, with the last real collection time and its
freshness. The heartbeat does not alarm on the pause, so issue #424 can close while this incident is
still open. Failures in every other stage still alarm.

**Reactivate.**

1. Set the variable `BOLAGSVERKET_BULK_ENABLED` to `true` in the `anton-portfolio` environment.
2. Wait for the next enrichment run, or start one, then run `python scripts/run_summary.py <run-id>`.
3. Require a `register: X of Y followed employers found` line and `files_read` above 0.
4. If the host refuses again, delete the variable. Record the rejected body before asking
   Bolagsverket about access from GitHub Actions.
5. After a success, remove `when_env` and `pause` from both steps, the variable from
   `data-subject.yml`, and this section.

## Data Platform

Open `#platform` for the jobBricks catalog. Use `#platform?view=catalog&table=int_canonical_jobs&tab=schema` to inspect a model. Select a column to see its profile, documented tests and any explicit SQL assignment of NULL. Follow upstream references in Lineage. The old ER link opens this view.

### What the measurements mean

- The catalog covers successful job models in one dbt invocation. `helpers/observability/catalog.py` joins `manifest.json` and `run_results.json` with DuckDB columns. Only test nodes count as tests. Tests in failed attempts appear in Runs when results survived. A passed snapshot says nothing about a later failed attempt.
- dbt dependencies describe transformations. Reviewed export edges describe delivery contracts. Neither establishes foreign keys or automatic column lineage. To add a model, include it in the job build, describe its grain and columns in dbt and test the keys. Review any new export mapping, sample projection and value validator separately. Run `platform/tests/architecture/test_platform_catalog.py` before publishing.
- Row counts cover materialized tables and selected views. Other views can have unknown totals. Profiles use the first 250 rows of Bronze and other unapproved views or up to 5,000 elsewhere. NULL rates and distinct counts describe that prefix. Row order can change. Filters search at most 40 approved rows per sample. Never infer a population rate from these rows.
- Open jobs count distinct open Data/IT IDs in `gold.dim_job`. Identified employers have a nonempty organisation number. Each source contributes a job once through stored, nonduplicate references. Exclusive means exactly one contributing source. Overlap counts the rest. Source totals can overlap. Board counts describe observed fetch outcomes, including successful empty boards. An OK result alone cannot distinguish cached and downloaded responses.
- `max(first_seen_at)` measures the latest timestamped first observation. For Platsbanken, `int_job_ad` derives `last_seen_date` from the source change date with a first-seen fallback. It can precede collection. Use the three job clocks above to assess freshness. Match rules and delivered classifications show only retained evidence. The public trace contains up to 12,000 approved references.

### Metric dictionary (`status/platform/<invocation>/intelligence.json`)

| Metric | Grain | Numerator / Definition | Denominator / Scope | Source model | Exclusions & limitations |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `dim_job_open_it` | Canonical vacancy | Distinct `canonical_job_id` where `current_status='open'` and `is_data_it` | Active canonical Swedish Data/IT pool | `gold.dim_job` | Excludes closed/expired/non-IT; differs from `ads.json + links.json` by same-source Platsbanken canonical merges |
| `exclusive_open_it` | Source × canonical vacancy | Open Data/IT canonical jobs where `source_count = 1` | Source's active canonical Data/IT jobs | `gold.fact_job_ad` × `gold.dim_job` | Exact marginal loss if that source were removed; discovery sources never counted as ads |
| `shared_jobs` / `pct_of_a` | Source pair | Distinct open Data/IT canonical jobs present in both `source_a` and `source_b` | Active canonical Data/IT jobs in `source_a` | `gold.fact_job_ad` × `gold.dim_job` | Computed over `source_origin='store'`, `is_open`, `not is_duplicate` |
| `corporate_annual_report_pct` | Legal entity (`sector='company'`) | Corporate ABs (`55xxxx`) with `report_year_end is not null` | Total corporate ABs in `dim_organisation` | `gold.dim_organisation` | Excludes public sector (`2xxxxx`), nonprofits, and name-only orgs from denominator |
| `discovery_funnel` | Web Discovery (`tavily`) | Queries → `web_candidates.json` → detected boards → verified OK → active (`positions>0`) → canonical open IT → exclusive | Boards explicitly listed in `web_candidates.json` | `raw/web_discovery/status.json`, `raw/job_ats/web_candidates.json`, `gold.fact_career_board_daily`, `gold.fact_job_ad` | Does not attribute pre-existing boards unless present in `web_candidates.json` |
| `ats_health.categories` | ATS board (latest day) | Count per root cause (`active`, `empty`, `invalid_tenant_404_410`, `rate_limited_429`, `auth_restricted_401_403`, `server_5xx`, `network_or_parse_error`, `truncated`) | Latest-day monitored boards (capped at 1,000 rows in public projection) | `gold.fact_career_board_daily`, `raw/_state/board_state.json` | Refreshed every 6h enrichment cycle |
| `annual_reports.years` | Employer × financial year | Distinct corporate orgs & non-null counts for `revenue`, `profit`, `employees` per fiscal year-end | Matched organisations in `annual_reports.json` | `raw/job_assistant/annual_reports.json`, `annual_reports_status.json` | Multi-year retained in bronze/JSON; `dim_organisation` projects latest year only; `newly_followed_unscanned` tracks newly followed orgs added after prior ZIPs |

### Publication and recovery

After successful publication, `helpers.observability.publish_catalog` matches the active job manifest to the dbt invocation. It runs a bounded generator (100 seconds, 30-second soft profiling budget, two DuckDB threads, 512 MB), uploads immutable details under `status/platform/<invocation>/`, rechecks the release and conditionally updates `status/platform-catalog.json`. The index retains ten previous summaries. History shows per-model test outcomes, type changes and sample NULL percentages. Older summaries without test counters show no result. A timeout can leave missing profiles or the previous index. Check the release ID before using it. A safe local check after a matching dbt build is `PYTHONPATH=platform python -m helpers.observability.catalog tmp/catalog-preview` from the repository root.

`status/platform-runs.json` retains 60 attempts keyed by run and attempt. The workflow tries to write it even after failure. The reported outcome covers data steps through that point. Hard stops, missing setup or unavailable storage can leave gaps. Compare Actions when an attempt is missing. Check the optional three-minute steps and public status CORS if metadata stops updating. They share the refresh lock and can delay queued work. Retry on the next scheduled refresh. Never reset data checkpoints for missing metadata. Review retention for unreferenced invocation directories separately and protect the active index and its files.

### Owner diagnostics

Public artifacts contain selected metadata and approved projections only. Keep the optional owner path disabled until D1 sessions and Google OAuth work. Verify `anton-portfolio-warehouse` has no public domain or public development URL. Bind that private bucket as `PLATFORM_DIAGNOSTICS` in Wrangler and set the Worker secret `OWNER_USER_ID` to the exact `google:<sub>` account ID. Configure Actions secrets `PLATFORM_OWNER_R2_ACCESS_KEY_ID` and `PLATFORM_OWNER_R2_SECRET_ACCESS_KEY` scoped to the private bucket and set the repository variable `PLATFORM_OWNER_DIAGNOSTICS=true`. The writer uses the existing R2 account ID.

`GET /api/platform/diagnostics` reads fixed projections under `control/v1/`. An optional numeric `id` requests Platsbanken evidence. Verify denial for anonymous, expired and other accounts, then verify private non-cacheable responses for the owner. Missing bindings or identity must deny access. Disable the writer and remove the binding to turn off diagnostics. Never copy these objects to public delivery.

## Execution Architecture

```mermaid
flowchart LR
  subgraph Enrich["Refresh job enrichment (every 6h, raw only)"]
    direction TB
    E1["1. Fast feeds: Links, JSearch, TED, eForms"] --> E2["2. Discovery: Tavily web_discovery -> ats --discover-only"]
    E2 --> E3["3. Poll ATS boards (conditional ETag/304)"]
    E3 --> E4["4. Register, Varsel, Bolagsverket, History, AI caches"]
    E4 --> E5["5. Bounded annual-report backfill (last)"]
    E5 --> E6["Store raw + _state in R2 & record run history"]
  end

  subgraph Core["Refresh the job assistant (every 4h, publishes release)"]
    direction TB
    C1["Restore raw + manifests (incl. job_links/ted/ats _manifest.jsonl)"] --> C2["Fetch sources (JobStream, JobSearch, PII redaction)"]
    C2 --> C3["Build & test warehouse (dbt: Bronze -> Silver -> Gold)"]
    C3 --> C4["Export delivery JSONs"]
    C4 --> C5["Validate DQ gates & publish versioned R2 release"]
    C5 --> C6["Record run history, GitHub Step Summary & Data Platform catalog"]
  end

  subgraph Health["Data heartbeat (hourly)"]
    H1["Verify active release, ingestion SLA & JobStream cursor"]
  end

  E6 -. "R2 raw/ + _state/" .-> C1
  C6 -. "status/ingestion.json + manifests/current.json" .-> H1
```

### Operational Quick-Check
- **Did jobs fetch & publish?** Check `Refresh the job assistant` step summary (`Execution summary` table) or `#platform?view=runs`.
- **Did Tavily run?** Open `Refresh job enrichment` → `Fetch sources` → `::group::web_discovery.py`, or inspect `#platform?view=sources&source=web_discovery`.
- **Which stage took longest or failed?** Open `#platform?view=runs` (stage issue counts appear in the table; click a run for the duration-bar timeline and `Show problem stages only`).
- **How to retry one subject or backfill?** Use Actions → *Run subjects* (`run-subject.yml`) with `subjects` and optional `ats-max-orgs`.

### Autonomous Employer Discovery (Sprint 3.0)
Discovery runs in four bounded, cost-aware stages without adding external services:
1. **Offline evidence extraction (`platform/bronze/job_assistant/employer_discovery.py --offline-only`)**: extracts official company domains and ATS links from already-stored JobAd Links (`employer_url`, `links[]`), Platsbanken/JobTech (`application_url`, `employer.url`), JSearch, ATS boards, and SCB register, persisting a resumable inventory at `raw/_state/employer_discovery.json`. Shared third-party ATS/job-board/agency portals (`platform/seeds/non_company_hosts.csv` + multi-org hosts claimed by `>= 3` legal entities) are rejected, SCB SNI `78%` staffing agencies are flagged as intermediaries and dampened in priority scoring, and `job_assistant.read_raw` restores `web_discovery/status.json` and `job_ats/web_candidates.json` for observability.
2. **Deterministic career-page & ATS discovery (`platform/bronze/job_assistant/ats_discover.py`)**: inspects homepage HTML, same-root career links/subdomains, bounded fallback paths (`/careers`, `/karriar`, `/jobs`, `/jobb`), bounded XML sitemaps (`robots.txt` `Sitemap:` / `/sitemap.xml`), and JSON-LD `JobPosting` (`@graph`/`ItemList`) under SSRF redirect validation, robots.txt checks, and a 2 MB streaming response cap.
3. **Tavily fallback (`platform/bronze/job_assistant/web_discovery.py`)**: preserves the `400`/month cap, targets only unresolved non-intermediary employers from `_state/employer_discovery.json`, and caches zero-hit queries for 30 days (`query_zero_hits`).
4. **Data Platform observability (`#platform?view=coverage&tab=discovery` & `#platform?view=sources`)**: displays allowlisted, URL-free discovery overview, employer-to-ATS funnel, method comparison, filterable top-200 queue with priority explanations, and explicit artifact availability (`available | artifact_missing | not_run | budget_exhausted`).

### Source Health, Cache Reasons & ATS Completeness (Sprint 3.0.1)
- **Separated health semantics:** `#platform?view=sources` and `intelligence.json` (`source_health`) independently report **Health** (`healthy | attention_required | degraded | failed | disabled | unknown`), **Execution outcome** (`success | partial_success | cached | skipped_disabled | degraded | failed`), **Data freshness** (`fresh | delayed | stale | not_applicable | unknown`), and **Last data retrieval** (`last_collection_at`, preserved across partial/cached runs alongside strict `last_full_success_at`).
- **Explicit cache reasons:** `source_runs.jsonl` records allowlisted `cache_reason` tokens (`already_reconciled_today`, `already_fetched_today`, `already_polled_today`, `daily_pacing_limit`, `monthly_budget_exhausted`, `queries_in_cooldown`, `disabled_or_missing_key`, `backlog_in_progress`, `upstream_incident`), rendered as concise bilingual explanations in the Sources inspector drawer.
- **ATS recovery & completeness:** Teamtailor custom-domain widget hints require live `/jobs.rss` XML corroboration before registration; `NOT_A_SLUG` filters infrastructure/placeholder subdomains (`tt`, `cdn`, `static`, `assets`, etc.); JSON-LD discovery distinguishes multi-job listing pages from single-job detail pages; Varbi 200 OK empty portals with Varbi markers are classified as `valid_empty`; Workday pagination supports up to 25 pages (500 jobs); Teamtailor RSS boards at `>= 100` items are flagged `likely_truncated_100`; and ReachMee remains explicitly `detected` + `unsupported` because its public endpoints require per-tenant validator tokens/auth.

## Secrets and variables

All in the `anton-portfolio` environment. The callers of `data-subject.yml` pass
`secrets: inherit`; a step gets only the secrets its `secrets` list names.

| Workflow | Secrets | Variables |
|---|---|---|
| every data workflow | `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` | `R2_PUBLIC_BASE`, `RETENTION_APPLY` (optional) |
| `refresh-job-enrichment.yml` | the four above, `CLOUDFLARE_AI_TOKEN` (optional, preferred over `CLOUDFLARE_API_TOKEN`) or `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` (industry/seniority/TED NLP), `BOLAGSVERKET_CLIENT_ID` and `BOLAGSVERKET_CLIENT_SECRET` (optional, `companies.py`), `JSEARCH_API_KEY` (optional, `jsearch.py`), `WEB_DISCOVERY_API_KEY` (optional, `web_discovery.py`) | `CLOUDFLARE_ACCOUNT_ID` (optional fallback), `WEB_DISCOVERY_PROVIDER` (`tavily` \| `brave` \| `serper` \| `exa`), `BOLAGSVERKET_ENABLED` (`true` to enable `companies.py`; defaults to `false`, emitting `skipped_disabled`), `BOLAGSVERKET_BULK_ENABLED` (`true` to run `register.py` and `annual_reports.py`; paused by default during the [open incident](#open-incident-bolagsverket-bulk-files)), `SENIORITY_SHADOW_ENABLED` (`true` to run `seniority_shadow.py`; off by default) |

`R2_PUBLIC_BASE` is `https://data.antonernstsson.com/`.

## Adding a subject

1. Add its entry to `platform/orchestration/pipeline.yml`: steps in order, `group`, `schedule`, `sla`, `write`,
   and `raw` if it stores files in R2. A subject that fetches gets a `lane`.
2. Fetch through `platform/helpers/storage/rawstore.py` (`fetch` or `store`): that gives the fetch
   log, the refetch of only what changed, the answer checks and the hash check.
3. Give its files to a group in `platform/configs/delivery/`.
4. `python platform/orchestration/pipeline.py run <subject> --with-needs --dry-run`, then Actions → Run
   subjects, with its name.
