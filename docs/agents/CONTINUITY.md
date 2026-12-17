# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-17 [CODE] Sprints 1.6 + 2 + 2.5 on `sprint/2.5-job-discovery-coverage` (from `origin/main` `cdc2fbb7`, uncommitted). Sprint 1.6 fixed Incidents A–E (`heartbeat.py`/`ingest_status.py`/`pipeline.py`, `ted_nlp.py` TypeError + `rawstore.RAW`, ATS 58-board `reachmee`/Workday 429/cooldown, `annual_reports.py` cooldown, `companies.py` 401 diagnostics) + Data Platform profiling & `status/platform/` retention.
- 2026-12-17 [CODE] Sprint 2 removed 3 dead CSS files, 610 CSS LOC, 13 unused Python imports, dead helpers, duplicate `sha256`/`utc_now`/`write_rows`/`parsePublishedMs`/`prettyRole`, hash-pinned `pyyaml` in `build-warehouse.yml`, and fixed 10 outdated docs.
- 2026-12-17 [CODE] Sprint 2.5 coverage expansion: removed broad `except Exception: return []` silent-loss guards in `export.py` & `organisations.py` (and fixed missing `d.domain` in `organisations.json`); expanded Swedish geography (`ats.is_sweden`) to all major Swedish municipalities/counties with country precedence; added pre-SSYK all-occupation employer & ATS discovery in `links.py` (`ats_discovery_latest.json`); wired domain-only `web_candidates.json` into `ats_discover.py`; added Pinpoint + BambooHR public ATS adapters & resilient JSON-LD `ItemList -> item` parsing; added Data Platform **Coverage** view (`CoverageView.tsx`).
- 2026-12-17 [TOOL] Verified: 340/340 Python tests, `npm run verify:quick` (check, format:check, 51/51 unit/worker tests, knip), `npm run build`, `ruff F401=0`, 13/13 gold tables data-equivalent. No commits, pushes, or cloud writes.

## Open
- [NEXT] Authorize commit/push/PR merge for `sprint/2.5-job-discovery-coverage` -> `dev` -> `main`, then verify `Data heartbeat` turns green after the next `Refresh job enrichment` run.
- [USER-PENDING] Optional: set `WEB_DISCOVERY_PROVIDER=brave` + `WEB_DISCOVERY_API_KEY` in GitHub Secrets to activate web discovery; verify/unset `BOLAGSVERKET_CLIENT_ID`/`SECRET`; decide Phase 5 (`jobs_analysis`/`history.duckdb` has 0 frontend consumers); apply D1 `0004` + Cloudflare OAuth/Owner Diagnostics secrets.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
