# Swedish Job Search & Employer Intelligence (`#jobs`)

**Live: [antonernstsson.com/#jobs](https://antonernstsson.com/#jobs)**

A production data product that brings Sweden's open Data/IT job ads, employer registers, annual reports, public IT contract awards, and direct career boards into one searchable feed. I use it daily to find roles worth applying to and to evaluate employers before sending an application. Visitors and recruiters can explore the same live board, configure their own technology stack, inspect every employer's facts beneath each ad, and follow the original application link.

## Features

| Feature | Behavior |
|---|---|
| Interactive HiDPI Canvas Map (`#jobs?view=map`) | Explore all matching vacancies in a viewport-locked, 120fps HiDPI `<canvas>` map grouped by employer industry, role family, seniority, employer type, or employer — with animated card regrouping, seniority-colored sharp cards ordered `Junior → Mid → Not specified → Senior`, inline dock filters, a floating right-edge Filters drawer, radial card-parting popup, and a lossless structured ad reader (`Description`, `Responsibilities`, `Requirements`, `Nice to have`, `Offer & practical`). |
| Overview "New jobs matching your stack" | Surfaces newly published vacancies matching your configured tech stack, location, and experience window (`Today`, `Last 3 days`, `Last 7 days`, `Last 14 days`) with cross-source deduplication, match reasons, and persisted preferences (`localStorage` for guests + D1 `/api/jobs/preferences` sync for the owner). |
| Multi-source scheduled collection | Collects new, updated, and closed ads automatically every two hours from JobTech's JobStream and daily from JobSearch, JobAd Links, JSearch, JobTech archives, 400+ public ATS career boards (Teamtailor, Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Workable, Personio), TED eForms procurement awards, SCB's company register, Bolagsverket bulk annual reports, and Arbetsförmedlingen varsel. |
| Search, role profiles & requirement filters | Search titles, employers, skills, and municipalities. Filter by role profile, technology, county, employer type (direct, consultancy, staffing, public), seniority, work mode (`Remote`, `Hybrid`, `On-site`), security clearance exclusion, and publication date. |
| Own stack & weighted requirement matching | Pick your own technology stack (`My stack`) directly in the browser. Required skills (`Krav`) extracted from the ad text are weighted 2× above nice-to-have skills (`Meriterande`), alongside role-level Core Technology shares across the market. |
| Duplicate detection & legal-entity resolution | Deduplicates listings within and across job boards while preserving links to contributing sources. Resolves employers to Luhn-validated Swedish organisation numbers (`dim_organisation`), unifying Platsbanken ads, external boards, ATS career pages, and TED winners under one canonical name and alias set. |
| Employer dossier & early hiring signals | Opening any ad shows the employer's facts beneath it: SNI 2025 industry, Bolagsverket annual-report turnover/result/headcount, industry redundancy notices (varsel), 12-month hiring cadence, direct career-board openings, recent TED IT contract awards (`Upcoming roles`), and a gated 60-day hiring probability signal. |
| Privacy-first full-text review | Full public ad text is scrubbed with regex rules plus a Swedish BERT NER model (`names.py`) to redact recruiter names, e-mails, and phone numbers before publication. Includes similar ads, `.ics` calendar export for deadlines, and direct application links. |
| Personal shortlist (isolated from public feed) | Save, mark applied, or close any ad (including external `links-*` listings). Personal state is stored in Cloudflare D1 behind a bearer-token Worker API with client-side queueing and stays completely separate from the public R2 releases. |
| Market analytics (`#jobs?tab=market`) | Tracks weekly, monthly, and yearly Data/IT demand, skill trends, rising terms, top hiring employers, and 30-day median time-to-close by occupation. |

## Medallion Pipeline & Validation Architecture

```mermaid
flowchart LR
    subgraph Sources["External Sources"]
        JT["JobTech JobStream / JobSearch / Links / Archives"]
        ATS["400+ Public ATS Career Boards"]
        TED["EU TED eForms IT Awards"]
        REG["SCB SNI 2025 · Bolagsverket Reports · AF Varsel"]
    end

    subgraph Bronze["Bronze (Raw + Staging)"]
        RAW["Append/Merge Raw Store + Lineage Manifests"]
        STG["stg_* dbt Staging Views"]
    end

    subgraph Silver["Silver (Conformed & Enriched)"]
        NER["Swedish BERT NER Redaction (names.py)"]
        INT["int_* Conformed Ads, Dedup, Skills, Companies, TED"]
        REQ["Requirement Extraction (required/preferred, language, clearance, work_mode)"]
    end

    subgraph Gold["Gold (Star Schema + Marts)"]
        STAR["dim_organisation · dim_calendar_day · fct_org_*"]
        MART["mart_job_assistant_* · mart_organisation_current · mart_org_skills"]
    end

    subgraph Serving["Validated Immutable Delivery"]
        DQ["3-Tier Gate: dbt Tests · 9/9 JSON Schemas · dq_gate 30% Row-Drop Guard · Domain Checks"]
        R2["Cloudflare R2 Content-Addressed Releases + CAS Manifest"]
        APP["React + TypeScript SPA · Cloudflare Worker + D1 Shortlist"]
    end

    Sources --> RAW --> STG --> INT --> STAR --> MART --> DQ --> R2 --> APP
    RAW --> NER --> STG
    INT --> REQ --> DQ
```

### Engineering Guarantees

All 16 `job_assistant` Gold models read exclusively from Silver (`0` Gold-to-Bronze bypasses), enforced automatically in CI by `platform/tests/architecture/test_medallion_layers.py` and `import-linter`.

Critical ingestion steps (`ads.py`, `links.py`, `history.py`, `names.py`) fail loudly with exit code `1` and block publication if broken. Optional enrichments (`ats.py`, `ted.py`, `register.py`, `annual_reports.py`, `varsel.py`, `companies.py`, `industry.py`) log warnings and allow the board to refresh cleanly.

Every release must pass three pre-publish quality gates: (1) dbt `unique`, `not_null`, `accepted_values`, `relationships`, and `contract: enforced` tests, (2) Draft 2020-12 JSON Schema validation for all 9 `job-assistant/*.json` delivery artifacts, and (3) `dq_gate.py` row-drop anomaly detection (blocking >30% drops against the previous live release) plus domain `--check` assertions.

`release.py` uploads content-addressed artifacts to R2 and atomically swaps `manifests/current.json` with `If-Match` CAS retry. The UI computes staleness directly from `status.fetched_until` (the last ingested source timestamp).

## Sources & Coverage

| Source | Method & Cadence | What it adds |
|---|---|---|
| JobTech JobStream + JobSearch | Incremental 2-hourly cursor + daily 191-day reconciliation sweep (`allow_window_split=True`) | Every open and recently removed Platsbanken Data/IT ad with full text, deadlines, and workplace model |
| JobTech JobAd Links | Daily snapshot archive (SSYK `2511–2519`, `3511–3515`) | Vacancies published only on external Swedish job boards |
| JobTech Historical Archives | Incremental yearly/monthly archives | Rolling 1-year ad history and multi-year employer hiring counts |
| Public ATS Career Boards | Daily poll across Teamtailor, Greenhouse, Lever, Ashby, SmartRecruiters (paginated), Recruitee, Workable, and Personio (with partial-outage guard) | Open positions directly on employers' own career pages |
| TED eForms (EU) | Daily/monthly CPV `72000000`/`48000000` award notices & XML packages | Public-sector IT contract winners, lot values, and decision dates |
| SCB & Bolagsverket | Weekly free bulk register (`scb_bulkfil.zip`) + digital iXBRL annual reports + optional API | SNI 2025 industry, legal name, turnover, result, and headcount |
| Arbetsförmedlingen Varsel | Monthly Excel series | Industry redundancy context by SNI 2025 section |

## Posting Lifecycle

1. Collect: capture source ID, canonical and application URLs, publication and update timestamps, retrieval time, and raw payload provenance with incremental checkpoints.
2. Normalise: map records into shared Silver models (`int_job_assistant_ads`, `int_job_ads_all`, `int_job_links_ads`) using Stockholm local time for deadlines and explicit nulls for missing fields.
3. Deduplicate: use source IDs within feeds; across feeds match canonical URLs, Platsbanken IDs, and employer + headline rules (`int_job_links_dedup`), preserving links to contributing sources.
4. Classify & Enrich: extract canonical technologies, required vs. nice-to-have skills, language requirements, security clearance, work mode (`remote`/`hybrid`/`onsite`), and employer type/sector (`dim_organisation`). Keep uncertainty explicit when an ad omits its end client or sector.
5. Publish & Refresh: run all dbt tests, JSON Schemas, row-drop gates, and domain checks before swapping the immutable R2 release pointer. Personal review state in D1 stays tied to stable vacancy IDs (`ad_id` or `links-<uuid>`) and survives ad closure.

## Verification

- Architecture and contracts: `lint-imports` (Python layer rules), `platform/tests/architecture/` (Medallion boundaries, workflow invariants, pipeline spec), and `dbt parse` / `dbt build`.
- Pipeline hardening tests: `platform/tests/job_assistant/test_pipeline_hardening.py` and `test_requirements_export.py` verify fail-loud critical ingestion, `dq_gate.py` row-drop blocking, window splitting, ATS partial-outage guards, CAS manifest retry, and Swedish/English requirement extraction.
- Delivery and frontend checks: `npm run verify:quick` (TypeScript, Prettier, 56 Vitest unit tests, Knip), `npm run verify:delivery` (all 4 domain `--check` scripts + pipeline dry-run), and Playwright E2E/security suites.

For full field-level specifications and operational runbooks, see [job-assistant.md](job-assistant.md) and [job-market.md](job-market.md).
