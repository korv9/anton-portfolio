# Anton Ernstsson · Data Platform & Portfolio

Two live data products built on one Medallion data platform.

**Live: [antonernstsson.com](https://antonernstsson.com)**

- [Job search](docs/products/jobs/README.md) (`#jobs`, flagship): Sweden's open Data/IT job ads from Arbetsförmedlingen (JobStream/JobSearch), JobAd Links, JSearch, and 400+ employer ATS career boards (Teamtailor, Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Workable, Personio), enriched with SCB SNI 2025, Bolagsverket annual reports, AF varsel, and EU TED public IT contract awards. Explore roles in a classic List view or a 120fps HiDPI `<canvas>` Map (`#jobs?view=map`) with animated regrouping, seniority-colored cards, and a lossless structured ad reader; see new stack-matched vacancies on the Overview board with synced guest/account preferences; filter by tech stack (required weighted 2× over nice-to-have), role family, experience (`0–3 yrs`), work mode, language, and clearance; and track applications in a private D1 shortlist.
- [Allegora](docs/products/allegora/allegora-gcp.md) (`#fraga-lagen`): questions about Swedish law (SFS) and the EU AI Act, answered with quotes verified word for word against the legal text.

## Architecture & Engineering Highlights

The warehouse runs on Python, dbt Core, and DuckDB organised into `bronze/`, `silver/`, and `gold/` layers. Every `job_assistant` Gold model reads exclusively from Silver (`0` Gold-to-Bronze bypasses), enforced in CI by `import-linter` and `test_medallion_layers.py`.

Every scheduled GitHub Actions release passes three validation stages before publication: dbt schema, contract, and relationship tests; Draft 2020-12 JSON Schema contracts for all 9 `job-assistant` delivery artifacts; and `dq_gate.py` 30% row-drop anomaly detection plus domain `--check` scripts. Verified releases are written to content-addressed Cloudflare R2 paths and activated through an atomic `If-Match` CAS manifest swap.

The frontend is a React + TypeScript SPA served by Cloudflare Workers, with Cloudflare D1 for private shortlist state, Workers AI and Google Cloud Run for Allegora, Swedish BERT NER redaction of recruiter PII before publication, and Terraform (`infra/`) for Cloudflare and GitHub infrastructure.

## Run locally

```bash
npm ci
npm run data:restore    # download verified active R2 releases into frontend/public/data (Python 3)
npm run dev             # http://127.0.0.1:5173
npm run verify:quick    # TypeScript, Prettier, unit tests, Knip
npm run verify:delivery # domain --check scripts and pipeline dry-run
pytest                  # Python platform & architecture test suite
```

The site's data is not stored in Git: production reads versioned immutable releases directly from Cloudflare R2, and `npm run data:restore` restores the active releases locally for development and testing. See [the pipeline guide](docs/platform/pipeline.md) and [the development workflow](docs/platform/development.md).

## Repository map

| Folder | What it holds |
|---|---|
| [`platform/`](platform/README.md) | Medallion data platform (`orchestration/`, `bronze/`, `silver/`, `gold/`, `helpers/`, `schemas/`, `configs/`, `tests/`) |
| [`frontend/`](frontend/README.md) | React + TypeScript site and Vitest / Playwright tests |
| `worker/` | Cloudflare Worker: static assets, Allegora endpoints, Job search D1 shortlist API |
| [`scripts/`](scripts/README.md) | Verification, preflight, and workspace tooling |
| [`infra/`](infra/README.md) | Terraform for Cloudflare (R2, D1, custom domains) and GitHub |
| [`docs/`](docs/README.md) | Product, platform, and design documentation |
| `warehouse/` | Local DuckDB warehouse and raw files (gitignored; synced via R2) |
