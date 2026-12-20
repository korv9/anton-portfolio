# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-19 [CODE] Sprints 3.0 + 3.0.1 (Autonomous Employer Discovery, ATS Recovery, Source Health & Ingestion Diagnostics) implemented on uncommitted branch `sprint/3.0-autonomous-employer-discovery` (from `origin/main` `f9aaca39`):
  - **Discovery & resolution:** Restored discovery artifacts in `job_assistant.read_raw` (`pipeline.yml`), added single-source-of-truth `platform/seeds/non_company_hosts.csv` (106 hosts), `platform/helpers/employer_resolution.py`, `platform/bronze/job_assistant/employer_discovery.py`, updated `int_org_companies.sql` (`dim_organisation` clean domains `528 -> 1,814`, shared portals `20 -> 0`, SNI 78% agencies flagged) and `ads.py` (`employer_url`).
  - **ATS recovery & completeness:** Hardened `ats_discover.py`, `ats_adapters.py`, `ats.py`: 2 MB cap, redirect SSRF + robots checks, subdomain/fallback/sitemap career discovery, Teamtailor `/jobs.rss` corroboration + `NOT_A_SLUG` (`tt`, `cdn`, etc.), JSON-LD listing vs single-job detail classification, Varbi valid-empty HTML recognition, Workday pagination `10 -> 25` pages, Teamtailor 100-item truncation flag (`likely_truncated_100`), `gone`-board 14d cooldown, 30d Tavily negative-result cache (400/mo cap kept). ReachMee verified as requiring per-tenant validator tokens -> kept `detected` + `unsupported`.
  - **Source health & Data Platform UX:** Added `cache_reason` (`checkpoints.py`, `ads.py`, `jsearch.py`, `web_discovery.py`, `ats.py`) and `last_collection_at` (`runs.py`, `catalog.py`); added allowlisted `discovery` + `source_health` + `ats_health.completeness` to `intelligence.py`; upgraded `CoverageView.tsx` (`Discovery` tab) and `Operations.tsx` (`Sources` Health/Execution/Freshness columns, bilingual explanations, deep-links).
- 2026-12-19 [PILOT] Repeated exact 200-employer cohort (`0` Tavily queries, `65.2s`, `200/200` reconciled): verified supported ATS boards `4 -> 21` (`17` active + `4` valid empty, `14/14` `teamtailor_custom`), single-job JSON-LD false boards `3 -> 0`, raw positions `55 -> 192`, Sweden Data/IT `3 -> 44`, marginal net-new IT jobs `3 -> 42` (`14x`).

## Open
- [USER-REVIEW] Review combined Sprint 3.0 + 3.0.1 diff on `sprint/3.0-autonomous-employer-discovery`; authorize commit, push, PR to `dev` -> `main`, and controlled production rollout.
- [USER-PENDING] Bolagsverket credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); D1 `0004` + Cloudflare OAuth/Owner Diagnostics secrets.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
