# Airflow for the job ads

Airflow schedules the job assistant's ads near real time by polling: every ten minutes it reads the
changes JobStream has since the last stored cursor, removes people's names from the new and changed
texts and checks the publication files.

| DAG | Schedule | Does |
|---|---|---|
| `job_ads_near_realtime` | `*/10 * * * *` | `collect` > `analyse` > `build` > `publish`, each one stage of `platform/orchestration/realtime.py` |

## Start locally

Needs Docker with Compose v2 and about 3 GB of disk for the image. From the repository root:

```bash
docker compose -f infra/airflow/docker-compose.yml build
```

```bash
docker compose -f infra/airflow/docker-compose.yml up -d
```

Open http://localhost:8080, unpause `job_ads_near_realtime`, and follow the runs there. The DAG
starts paused. On Linux, set `AIRFLOW_UID=$(id -u)` in `infra/airflow/.env` first, so the files the
tasks write in the checkout belong to you.

Stop without losing the run history (it is in the `airflow-db` volume):

```bash
docker compose -f infra/airflow/docker-compose.yml down
```

`down -v` also deletes the metadata volume. The ad store, its cursor and the stage state are files in
the checkout (`warehouse/raw/job_assistant/`), so they survive either way.

## Settings

Put these in `infra/airflow/.env` (ignored by Git):

| Variable | Default | Meaning |
|---|---|---|
| `JOB_STREAM_OVERLAP_MINUTES` | `10` | how far before the cursor each read starts |
| `JOB_ADS_PUBLISH` | `local` | `local` checks the files only; `r2` uploads them with `release.py` |
| `AIRFLOW_JWT_SECRET` | a local placeholder | set a random value for anything beyond your own machine |
| `AIRFLOW_UID` | `50000` | the user the tasks write files as |

`JOB_ADS_PUBLISH=r2` also needs the R2 secrets that `release.py` reads.

## Only one scheduler

The hourly GitHub workflow `refresh-job-assistant.yml` writes the same store and release group. Before
publishing from Airflow with `r2`, set the repository variable `JOB_ADS_SCHEDULER` to `airflow`;
that workflow then skips its runs. Within one machine, `realtime.py` holds
`warehouse/raw/job_assistant.lock.tmp` (beside the store, and `.tmp` files are never pushed), so a manual run
cannot overlap a scheduled one; `realtime.py push` uploads the store under the same lock.

## Run a stage by hand

```bash
python platform/orchestration/realtime.py status
```

The stages are `collect`, `analyse`, `build` and `publish`. A stage whose input has not changed
since it last succeeded reports `skipped`.

