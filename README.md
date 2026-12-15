# Anton Ernstsson · jobBricks & Portfolio

Live site: **[antonernstsson.com](https://antonernstsson.com)** · Product: **[antonernstsson.com/#jobbricks](https://antonernstsson.com/#jobbricks)**

I am a junior data engineer in Linköping, Sweden (AI Developer, JENSEN Yrkeshögskola, June 2026), looking for a junior role in data engineering, software development, or applied AI.

This repository contains both my portfolio site and **jobBricks**, an end-to-end data product covering open Data/IT jobs in Sweden, employer financials, career boards, and won EU public IT contracts.

---

## Product Views (`#jobbricks`)

| View | Route | What it does |
| --- | --- | --- |
| **Overview** | `#jobbricks` | Quick entry point with stack matching and editorial chapters over the live job map. |
| **Map** | `#jobbricks?tab=ads&view=map` | Zoomable 2D Canvas brick-space (desktop + mobile pinch-to-zoom) across **Ads**, **Contracts**, and **Employers**, grouped by role, seniority, industry, employer, employer type, or won public contract. |
| **Employers** | `#jobbricks?tab=employers` | Company dossiers with Bolagsverket financials, industry layoffs (Varsel), hiring history (2021–2026), and an **Internal tech team vs. consultants** signal (direct hiring history, public TED IT vendors, and consultancy ad mentions). |
| **Upcoming** | `#jobbricks?tab=upcoming` | Hiring-outlook signals combining won EU IT contracts, verified ATS career boards, and historical hiring cadence. |
| **ER & Pipeline** | `#jobbricks?tab=architecture` | Interactive Bronze → Silver → Gold → Publish & D1 entity-relationship diagram listing all tables, PK/FK columns, and dynamic SVG relation arrows. |
| **Profile & CV** | `#jobbricks?tab=profile` | Google OAuth 2.0 (PKCE) login, synced saved jobs/notes/filters in Cloudflare D1, client-side PDF/text CV parsing, explainable 0–100 % CV matching, and one-click GDPR account/CV deletion. |

---

## Data Sources

All ingestion runs incrementally with checkpoints, conditional HTTP (`ETag` / `304 Not Modified`), and per-source failure isolation:

| Source | Cadence | What it provides |
| --- | --- | --- |
| **JobStream & JobSearch** (Arbetsförmedlingen / JobTech) | Hourly | Open & historical Swedish Data/IT ads, lifecycle events (open, edit, remove), structured skills and deadlines. |
| **JobAd Links** (JobTech) | Daily | External job-board listings (studentjob, career sites, etc.) deduplicated against Platsbanken. |
| **Direct ATS Career Boards** (3,000+ boards, 13 adapters) | Hourly / tiered | Positions straight from company career pages (Teamtailor, Workday, Greenhouse, Lever, Ashby, Varbi, ReachMee, JSON-LD, etc.). |
| **SCB Company Register** | Daily | Legal name, sector, SNI industry code, headquarters municipality, and domain for 9,200+ organisations. |
| **Bolagsverket Annual Reports** (iXBRL bulk, 2023–2026) | Daily (2 GB cap/run) | Net turnover, profit, average employees, and insolvency flags per fiscal year. |
| **Arbetsförmedlingen Varsel** | Monthly / daily check | Industry-level layoff notices by SNI section. |
| **EU TED / eForms** (CPV 72 & 48, Swedish buyers) | Daily | Awarded public IT contracts, buyer org numbers, winning suppliers, values, CPV roles, and extracted skills. |

---

## Data Platform & Architecture

```text
Bronze (Python ingestors)  ──►  Silver (DuckDB + dbt + Gemma fallback)  ──►  Gold (Star schema + 275 dbt tests)  ──►  Publish (Atomic R2 snapshot)
                                                                                                                               │
                                                                          Cloudflare Worker + D1 (OAuth PKCE, reviews, CVs) ◄──┴──► React / Vite UI
```

- **Entity resolution:** Every ad, career board, annual report, and EU tender is resolved to a 10-digit Swedish `organisation_number` in `dim_organisation`, keeping every view consistent.
- **Rules first, AI as cached fallback:** Deterministic rules extract 140+ technologies, experience ranges, required/preferred skills, work mode, and roles. Only ads left unspecified are classified by Gemma on Cloudflare Workers AI (cached by text hash inside a daily free-tier neuron budget).
- **Quality gate & atomic delivery:** Every release runs 275 dbt tests plus strict JSON Schema validation (`additionalProperties: false`). Only when all checks pass does `manifests/current.json` flip atomically to the new versioned R2 snapshot.
- **Zero always-on warehouse cost:** DuckDB builds run in GitHub Actions; static compressed JSON artifacts serve from Cloudflare R2; user state runs on Cloudflare Workers + D1.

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
