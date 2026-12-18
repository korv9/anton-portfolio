# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-18 [CODE] Sprints 2.9 & 2.9.1 (Source Intelligence, Employer Coverage, Reconciliation, Lineage & Production Verification) merged via `dev` -> `main`:
  - Added `platform/helpers/observability/intelligence.py` emitting allowlisted, PII-free `status/platform/<invocation>/intelligence.json` (reconciliation + reason codes, pairwise overlap, net-new Tavily conversion funnel, eligibility-aware employer coverage + top 200 opportunities, ATS root-cause health, multi-year annual-report matrix, and inspectable quality diagnostics with sample canonical IDs).
  - Fixed `vacancy_dedup.py` same-source `application_url` false-merge bug (distinct Platsbanken titles sharing a copy-pasted URL no longer collapse), fixed `mart_source_coverage_gap.sql` (`and c.is_data_it`), extended `evidence.py` with allowlisted `meta` + bounded lifecycle `events`, and added `followed_seen` tracking in `annual_reports.py`.
  - Extended `CoverageView.tsx` (6 sub-tabs: `Sources`, `Employers`, `ATS`, `Discovery`, `Annual reports`, `Reconciliation` with search/filters/pagination/drawers/sample links) and `Record.tsx` (ID/employer/org.nr/title search, match-rule explanations, lifecycle timeline). Documented Metric Dictionary in `docs/platform/pipeline.md`.
- 2026-12-18 [TOOL] Verified locally (`npm run verify:full` all 11 gates, `npm run verify:delivery`, 347/347 Python tests) and rolling out to production.

## Open
- [NEXT] Sprint 3.0: Resolve top 200 high-hiring employers missing domains/ATS (from live `intelligence.json` ranked inventory) and normalize missing municipalities on external ATS jobs.
- [USER-PENDING] Obtain valid Bolagsverket credentials later and set `BOLAGSVERKET_ENABLED=true`; decide Phase 5 (`history.duckdb`); apply D1 `0004` + Cloudflare OAuth/Owner Diagnostics secrets.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
