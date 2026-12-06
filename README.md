# Anton Ernstsson · Portfolio & Job Search Demo

My personal portfolio and a live demo of **Job search** (`#jobs`), a Swedish Data/IT vacancy and employer intelligence product built on a Medallion data platform.

**Live: [antonernstsson.com](https://antonernstsson.com)** · **[Job search demo](https://antonernstsson.com/#jobs)**

## What is live

- **Portfolio (`#start`):** Background, experience, education, thesis summary, CV viewer, and direct entry into the live Job search demo.
- **[Job search](docs/products/jobs/README.md) (`#jobs`):** Open Swedish Data/IT vacancies collected nationwide from Arbetsförmedlingen (JobStream/JobSearch), JobAd Links, JSearch, and employer ATS career boards (Teamtailor including custom career domains, Varbi, Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Workable, Personio), enriched with SCB SNI 2025 industries, Bolagsverket annual reports, Arbetsförmedlingen varsel, and EU TED public IT contract awards.
  - **Overview (`#jobs?tab=overview`):** "New jobs matching your stack" filtered by your tech stack, location, and experience window (`Today`, `7d`, `30d`), with cross-source deduplication and synced preferences (`localStorage` for visitors, D1 `/api/jobs/preferences` for the owner).
  - **List & 120fps HiDPI Canvas Map (`#jobs?view=map`):** Switch between a classic review list and an interactive, viewport-locked `<canvas>` map with animated regrouping, seniority-colored cards (`Junior → Mid → Not specified → Senior`), inline dock filters, a floating Filters drawer, radial card-parting preview, and a lossless structured ad reader (`Description`, `Responsibilities`, `Requirements`, `Nice to have`, `Offer & practical`).
  - **Employer Intelligence & Market (`#jobs?tab=employers`, `#jobs?tab=upcoming`, `#jobs?tab=market`):** Inspect employer financials, hiring cadence, direct career-board openings, TED contract awards, and market skill trends; track applications in a private Cloudflare D1 shortlist.

## Architecture & Engineering Highlights

The data platform runs on Python, dbt Core, and DuckDB organised into `bronze/`, `silver/`, and `gold/` layers. Every `job_assistant` Gold model reads exclusively from Silver (`0` Gold-to-Bronze bypasses), enforced in CI by `import-linter` and `test_medallion_layers.py`.

Every scheduled GitHub Actions release passes three validation stages before publication: dbt schema, contract, and relationship tests; Draft 2020-12 JSON Schema contracts for all 9 `job-assistant` delivery artifacts; and `dq_gate.py` 30% row-drop anomaly detection plus domain `--check` scripts. Verified releases are written to content-addressed Cloudflare R2 paths and activated through an atomic `If-Match` CAS manifest swap.

The frontend is a React + TypeScript SPA served by Cloudflare Workers, with Cloudflare D1 for private shortlist and preference state, Swedish BERT NER redaction of recruiter PII before publication, and Terraform (`infra/`) for Cloudflare and GitHub infrastructure.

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
| [`frontend/`](frontend/README.md) | React + TypeScript portfolio & Job search demo, plus Vitest / Playwright tests |
| `worker/` | Cloudflare Worker: static assets and Job search D1 shortlist & preferences API |
| [`scripts/`](scripts/README.md) | Verification, preflight, and workspace tooling |
| [`infra/`](infra/README.md) | Terraform for Cloudflare (R2, D1, custom domains) and GitHub |
| [`docs/`](docs/README.md) | Product, platform, and design documentation |
| `warehouse/` | Local DuckDB warehouse and raw files (gitignored; synced via R2) |
