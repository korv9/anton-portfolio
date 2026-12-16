# Storage and serving

Where the data lives and how the site finds a file. What builds and publishes the data, and
when, is in [pipeline.md](pipeline.md). The rules for a versioned release are in
[r2-delivery-contract.md](r2-delivery-contract.md).

## What is stored where

| What | Where | Written by |
|---|---|---|
| Code, dbt models, seeds, schemas, test fixtures | Git | Commits |
| The site's data files | R2 bucket `anton-portfolio`, `releases/<group>/<id>/files/` | A group's publish step |
| Raw source files, derived files, the DuckDB warehouse | R2 bucket `anton-portfolio`, under `warehouse/` (including `raw/_state/` checkpoints and source runs), except the `LOCAL_ONLY` folders | `pipeline.py push`, `build-warehouse.yml` |
| The owner's marks on ads | Cloudflare D1, through the Worker | The Worker |
| Secrets | GitHub and Cloudflare secrets | By hand |

Treat the bucket as public. `LOCAL_ONLY` in `platform/helpers/storage/warehouse_store.py`
excludes raw JobSearch, JobStream and ATS answers (`job_assistant/raw`, `jobtech/stream/raw`,
`job_ats/raw` under the raw root). They can contain personal details. This filter affects new
transfers. Audit older objects separately. Export withholds ad texts awaiting name checks.

## How the site resolves a path

Components ask for logical paths such as `job-assistant/ads.json`, never URLs.
`frontend/src/dataSource.ts` turns the path into a URL.

The production site reads every data file from the active R2 releases. A production build reads
`https://data.antonernstsson.com/manifests/current.json` (`PRODUCTION_MANIFEST` in
`dataSource.ts`; `VITE_R2_MANIFEST_URL` replaces it, and `VITE_DELIVERY_MODE=local` reads the
local copy, as the CI and `verify:full` builds do), and resolves each logical path through the
group manifests. A new release is live without a commit or a deploy. No data is in Git:
`frontend/public/data` is ignored, and the built site carries no data files.

Locally and in CI, `npm run data:restore` (`platform/helpers/publish/restore.py`) writes the active
releases into `frontend/public/data`, each file checked against its manifest; a file that already
matches is kept. It reads the bucket's public address and needs no credentials. It also writes
`catalog.json` and `delivery.json` for that copy (`helpers.publish.catalog`).

## Adding a delivered file

1. Write it under `frontend/public/data/<product>/` from the subject's export step.
2. Read it by logical path through `dataSource.ts`.
3. Give it to a delivery group in `platform/configs/delivery/`, with a JSON Schema in
   `platform/schemas/delivery/` if it is a contract.
4. Run the subject (`run-subject.yml`): its group's next release carries the file.

## The bucket's address

`r2.dev` is rate-limited. The production data domain is `https://data.antonernstsson.com/`, set as
the repository variable `R2_PUBLIC_BASE`. `infra/cloudflare/r2-cors.json` lists the origins
allowed to read the bucket. Setting up the domain is in [deploy.md](deploy.md).
