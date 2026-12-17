# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-17 [CODE] Sprint 2.7 finalized on `sprint/2.7-orchestration-visibility` (from `origin/main` `c091fdde`):
  - Fixed P0 manifest gap (`50082597689`) in `pipeline.yml`, reordered `job_enrichment` (`ingest_timeout: 45`), split `data-subject.yml` into 3 native steps (`Fetch sources`, `Build and test warehouse (dbt)`, `Export delivery artifacts`), added `::group::`, `skipped_budget`, `skipped_disabled`, and rich source metrics in `runs.py` / `GITHUB_STEP_SUMMARY` / `Runs.tsx`.
  - Upgraded `web_discovery.py` (Tavily `Authorization: Bearer`, >=30 deduplicated queries, 7-day cooldown, monthly budget pacing <=400/mo, `finally` persistence) and `ats.py` (same-day incremental polling of newly discovered boards).
  - Postponed Bolagsverket company API via `BOLAGSVERKET_ENABLED=false` default in `data-subject.yml` (`companies.py` emits `skipped_disabled`, preserves existing `companies.json`, SCB, and annual-report bulk ingestion; activate later via repo var `BOLAGSVERKET_ENABLED=true`).
  - Fixed `PHONE` regex false positive on `DD-MM-YYYY` dates in `helpers/job_content.py` (allowing only `08` for 2-digit area codes + excluding calendar dates while keeping all real Swedish/international phone redaction intact).
- 2026-12-17 [TOOL] Verification in progress: `verify:full` + `verify:delivery` + controlled production rollout (`refresh-job-enrichment` -> `refresh-job-assistant` -> `data-heartbeat`).

## Open
- [NEXT] Complete production rollout and measure actual unique Swedish Data/IT job coverage (Platsbanken vs external ATS/Tavily).
- [USER-PENDING] Obtain valid Bolagsverket credentials later and set `BOLAGSVERKET_ENABLED=true`; decide Phase 5 (`history.duckdb`); apply D1 `0004` + Cloudflare OAuth/Owner Diagnostics secrets.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
