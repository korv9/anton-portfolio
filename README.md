# Anton Ernstsson · Portfolio

I'm a junior data engineer in Linköping, Sweden. I graduated as an AI Developer from JENSEN
Yrkeshögskola in June 2026 and I'm looking for a junior role in data engineering, software
development or applied AI.

This repository is my portfolio site and the project I show on it: **jobBricks**, a live search
over every open Data/IT job in Sweden, built end to end on my own data platform.

**Site: [antonernstsson.com](https://antonernstsson.com)** ·
**Demo: [jobBricks](https://antonernstsson.com/#jobbricks)** ·
**[CV (PDF)](frontend/public/cv/Anton_Ernstsson_CV_final.pdf)** ·
**[LinkedIn](https://www.linkedin.com/in/anton-ernstsson)** ·
**[anton.ernstson@gmail.com](mailto:anton.ernstson@gmail.com)**

## About me

I like taking a question, digging through the data and building something people can use, from
the ingestion job to the screen someone reads it on.

| Where | Role | What I did |
|---|---|---|
| Avtalat, Jan–Jun 2026 | Analytics Engineer (internship) | Extended a Freshservice ETL pipeline in Azure Databricks (PySpark, Spark SQL), built Power BI reports and semantic models with DirectQuery and DAX, and ran a reproducible NLP analysis of 21,633 incident records |
| Fora AB, Nov 2025–Jan 2026 | Data Engineer (internship) | Built Python, PySpark and Spark SQL pipelines loading 80,000+ Freshservice records into an Azure Databricks lakehouse, with incremental Bronze/Silver/Gold processing and a Gold-layer star schema |
| JENSEN Yrkeshögskola, 2024–2026 | AI Developer (YH) | Degree project: finding recurring IT problems with NLP, clustering 16,811 incidents into 121 groups with sentence-transformers, UMAP and HDBSCAN |

**Tools I use:** Python, SQL, PySpark, Azure Databricks, dbt, DuckDB, Power BI, React,
TypeScript, Cloudflare Workers, GitHub Actions, Terraform.

## The demo: jobBricks

When I started looking for my next role, I kept asking which jobs actually used the tools I
knew, and which ones had appeared since I last looked. jobBricks answers both in one place, and I
use it every day in my own search.

| View | What it does |
|---|---|
| New jobs matching your stack | Pick your technologies, place and time window and see the ads published since you last looked, deduplicated across sources |
| List and map | Browse every matching ad as a list or on an interactive canvas map grouped by industry, role, seniority or employer, and open any ad as a structured reader |
| Employer facts | Every ad shows its employer's industry, annual-report figures, hiring history, direct career-board openings and public IT contract awards |
| Market | Weekly, monthly and yearly Data/IT demand and skill trends |

Ads come from Arbetsförmedlingen (JobStream, JobSearch, JobAd Links and the archives), JSearch and
employers' own career boards, enriched with SCB's company register, Bolagsverket's annual reports,
redundancy notices (varsel) and EU TED contract awards. Product details:
[docs/products/jobs/README.md](docs/products/jobs/README.md).

### How it is built

The data platform is Python, dbt Core and DuckDB in `bronze/`, `silver/` and `gold/` layers, and
Gold reads only from Silver (CI enforces it with `import-linter` and an architecture test). GitHub
Actions refreshes the job ads every two hours and the slower sources daily or weekly.

Nothing is published before it passes dbt schema and relationship tests, a JSON Schema contract
for every delivered file, a row-drop anomaly gate and per-domain checks. A release is written to
content-addressed paths in Cloudflare R2 and switched on with an atomic manifest swap. Recruiter
names, e-mails and phone numbers are removed from the ad text first, with rules and a Swedish
BERT NER model.

The site is a React and TypeScript single-page app served by a Cloudflare Worker, with Cloudflare
D1 for my private shortlist and Terraform for the Cloudflare and GitHub setup.

More: [the pipeline guide](docs/platform/pipeline.md) and
[the R2 delivery contract](docs/platform/r2-delivery-contract.md).

## Run it locally

```bash
npm ci
npm run data:restore    # download the active data releases from R2 into frontend/public/data (Python 3)
npm run dev             # http://127.0.0.1:5173
npm run verify:quick    # TypeScript, Prettier, unit tests, Knip
PYTHONPATH=platform pytest  # the Python platform and architecture tests
```

The data is not stored in Git: the site reads versioned releases from Cloudflare R2, and
`npm run data:restore` fetches the active ones for local development. See
[the development workflow](docs/platform/development.md).

## Repository map

| Folder | What it holds |
|---|---|
| [`frontend/`](frontend/README.md) | The portfolio site and jobBricks (React + TypeScript), with Playwright and unit tests |
| [`platform/`](platform/README.md) | The data platform behind jobBricks (`orchestration/`, `bronze/`, `silver/`, `gold/`, `helpers/`, `schemas/`, `configs/`, `tests/`) |
| `worker/` | Cloudflare Worker: static files and the jobBricks shortlist and preferences API (D1) |
| [`scripts/`](scripts/README.md) | Verification, preflight and workspace tooling |
| [`infra/`](infra/README.md) | Terraform for Cloudflare (R2, D1, custom domains) and GitHub |
| [`docs/`](docs/README.md) | Product, platform and design documentation |
