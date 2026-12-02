# Anton Ernstsson · portfolio

Two products on one data platform.

**Live: [antonernstsson.com](https://antonernstsson.com)**

- **Job search** (`#jobs`): every open Data/IT job ad in Sweden, from Arbetsförmedlingen and
  other job boards. Search, filter by technology and employer, open the whole ad with the
  employer's facts beneath it, and save, apply and close.
- **Allegora** (`#fraga-lagen`): questions about Swedish law and the EU AI Act, answered with
  quotes checked word for word against the legal text.

## Run it

```bash
npm ci
npm run data:restore   # the active R2 releases into frontend/public/data, verified (Python 3)
npm run dev            # http://127.0.0.1:5173
npm run verify:quick   # types, formatting, unit tests
```

The site's data is not in Git: it is the active R2 releases, which the production site reads
directly and `data:restore` copies for development and tests. Rebuilding a subject is described
in [the pipeline](docs/platform/pipeline.md) and [the development workflow](docs/platform/development.md).

Most of the code is written with AI agents; [CLAUDE.md](CLAUDE.md) holds the rules they work by.

## Repository map

| Folder | What it holds |
|---|---|
| [`platform/`](platform/README.md) | The data platform by medallion layer: `orchestration/`, `bronze/`, `silver/`, `gold/`, shared `helpers/` and `schemas/` |
| [`frontend/`](frontend/README.md) | The React site and its tests |
| `worker/` | The Cloudflare Worker: static assets, Allegora's endpoints, the job search API |
| [`scripts/`](scripts/README.md) | Verification and workspace tools |
| [`infra/`](infra/README.md) | Terraform for Cloudflare and GitHub, the Airflow stack |
| [`docs/`](docs/README.md) | One document per topic |
| `warehouse/` | The local DuckDB warehouse and raw files; gitignored, stored in R2 |
| `PROJECTS.md`, `CONTINUITY.md` | What each project is and where it stands; where the last session stopped |
