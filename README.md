# Anton Ernstsson · jobBricks & Portfolio

Live site: **[antonernstsson.com](https://antonernstsson.com)** · Product: **[antonernstsson.com/#jobbricks](https://antonernstsson.com/#jobbricks)**

I am a junior data engineer in Stockholm, Sweden (AI Developer, JENSEN Yrkeshögskola, June 2026), looking for a junior role in data engineering, software development, or applied AI.

This repository contains both my portfolio site and **jobBricks**, an end-to-end data product covering open Data/IT jobs in Sweden, employer financials, career boards, and won EU public IT contracts.

---

## Product Views (`#jobbricks`)

| View | Route | What it does |
| --- | --- | --- |
| **Overview** | `#jobbricks` | What jobBricks does, shown with live data: jobs by role, source and level, a CV example, and new public contracts beside related jobs. |
| **Map** | `#jobbricks?tab=ads&view=map` | Zoomable 2D Canvas brick-space (desktop + mobile pinch-to-zoom) across **Ads**, **Contracts**, and **Employers**, grouped by role, seniority, industry, employer, employer type, or won public contract. |
| **Employers** | `#jobbricks?tab=employers` | Company dossiers with Bolagsverket financials, industry layoffs (Varsel), hiring history (2021–2026), and an **Internal tech team vs. consultants** signal (direct hiring history, public TED IT vendors, and consultancy ad mentions). |
| **Upcoming** | `#jobbricks?tab=upcoming` | Hiring-outlook signals combining won EU IT contracts, verified ATS career boards, and historical hiring cadence. |
| **ER & Pipeline** | `#jobbricks?tab=architecture` | Interactive Bronze → Silver → Gold → Publish & D1 entity-relationship diagram listing all tables, PK/FK columns, and dynamic SVG relation arrows. |
| **Profile & CV** | `#jobbricks?tab=profile` | Google OAuth 2.0 (PKCE) login, synced saved jobs/notes/filters in Cloudflare D1, client-side PDF/text CV parsing, explainable 0–100 % CV matching, and one-click GDPR account/CV deletion. |

---

## Data Sources

The [pipeline](docs/platform/pipeline.md) schedules core jobs every four hours and secondary work every six hours.
Actual starts depend on GitHub Actions. Each secondary source can reuse an earlier snapshot.

| Source | Refresh policy | What it provides |
| --- | --- | --- |
| JobStream and JobSearch | Required stream, complete initial search, optional daily reconciliation | Swedish Data/IT ads, lifecycle events, skills and deadlines |
| JobAd Links, JSearch with a key | Daily snapshots when available | External listings deduplicated against Platsbanken |
| Direct ATS career boards | Daily polling, up to 3,000 boards per batch | Company vacancies. Actual coverage depends on discovery, response quality and time left |
| SCB register and Bolagsverket | Bulk register and optional company API | Legal name, activity and SNI industry where known |
| Bolagsverket annual reports | From 2023, up to 0.5 GB per batch including incomplete transfers | Turnover, result and average employees per fiscal year |
| Arbetsförmedlingen varsel | Monthly series | Layoff notices by industry |
| EU TED and eForms | Swedish buyers, CPV 72 and 48 | Awards, suppliers, values and extracted skills |

---

## Data Platform & Architecture

```text
Bronze (Python) -> Silver (DuckDB + dbt) -> Gold (marts and exports) -> R2 releases
Cloudflare Worker + D1 (OAuth PKCE, reviews, CVs) <-> React / Vite UI
```

- **Entity resolution** links ads, boards, reports and tenders to Swedish organisation numbers when the evidence supports a match. Some employers remain unresolved.
- **Rules first, AI as cached fallback:** Deterministic rules extract 140+ technologies, experience ranges, required/preferred skills, work mode, and roles. Only ads left unspecified are classified by Gemma on Cloudflare Workers AI (cached by text hash inside a daily free-tier neuron budget).
- **Quality gates** check dbt results, delivery schemas and row counts before switching the R2 manifest. [Data Platform](docs/platform/pipeline.md#data-platform) shows executed dbt tests separately from models and seeds. Open `#platform` to inspect the catalog, source coverage, run history and lineage.
- **Zero always-on warehouse cost:** DuckDB builds run in GitHub Actions; static compressed JSON artifacts serve from Cloudflare R2; user state runs on Cloudflare Workers + D1.

---

## Engineering History

jobBricks is built in documented, evidence-backed engineering sprints (Sprints 1.6–3.9.2), each recording production baselines, root causes, verification gates, and post-deploy results:

- **Sprint Index:** [docs/sprints/README.md](docs/sprints/README.md) — chronological log of reliability, autonomous ATS discovery, employer MDM, financial analytics, applied NLP/ML, contract-to-job intelligence, and Medallion data contracts.
- **Architecture & Decisions:** [Pipeline Architecture](docs/platform/pipeline.md) · [Data Quality & Contracts](docs/platform/data-quality.md) · [Architecture Decision Records (ADRs)](docs/adr/README.md).
- **Live Data Platform:** [Overview](https://antonernstsson.com/#platform) · [Catalog](https://antonernstsson.com/#platform?view=catalog) · [Coverage](https://antonernstsson.com/#platform?view=coverage) · [Data Quality](https://antonernstsson.com/#platform?view=quality) · [Pipeline Runs](https://antonernstsson.com/#platform?view=runs) · [Lineage](https://antonernstsson.com/#platform?view=lineage).

---

## Repository Structure

```text
frontend/     React 19 + TypeScript + Vite SPA (home/, jobs/, site/, ui/bricks/)
worker/       Cloudflare Worker API: Google OAuth PKCE, D1 reviews/preferences/CVs, rate limits
platform/     Python + DuckDB + dbt Medallion warehouse (bronze/, silver/, gold/, helpers/, orchestration/, tests/)
infra/        Terraform (Cloudflare R2/D1/domains/CORS + GitHub branch protection & environments)
scripts/      Local verification, security-header checks, taxonomy sync, and live site health checks
docs/         Architecture, delivery contracts, security, deploy, and Design System v4 specs
```

---

## Local Development & Verification

### Frontend & Worker

```sh
npm install
npm run dev           # Local Vite dev server at http://127.0.0.1:5173
npm run format:check  # Prettier check across frontend, tests, and worker
npm run check         # TypeScript typecheck (frontend, tests, worker)
npm run test:unit     # Unit tests (CV match, job logic, Worker OAuth & D1 tenant isolation)
npm run build         # Production Vite bundle -> dist/
```

### Data Platform (Python / DuckDB / dbt)

```sh
pip install -e .
pytest platform/tests/ -q
dbt build --project-dir platform --profiles-dir platform --select tag:job_assistant --indirect-selection buildable
```

---

## Security, Privacy & Documentation

- **No secrets in git:** API tokens, OAuth client secrets, and R2 keys live exclusively in GitHub Secrets and Cloudflare Worker Secrets; `security.yml` runs secret scanning and dependency audits on every PR.
- **PII redaction:** Personal names and contact details are stripped from ad text before leaving the raw layer.
- **GDPR controls:** CV PDF parsing runs locally in the browser; storing raw CV text is opt-in; deleting a CV or account removes all rows immediately (`ON DELETE CASCADE` in D1).
- **Further reading:** See [docs/README.md](docs/README.md), [docs/site/design-system.md](docs/site/design-system.md), [docs/platform/pipeline.md](docs/platform/pipeline.md), [docs/platform/security.md](docs/platform/security.md), and [docs/platform/deploy.md](docs/platform/deploy.md).
