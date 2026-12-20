# Continuity

Active multi-project handover. Replace stale lines instead of appending history (keep under ~35 lines).
Sprint history lives in [docs/sprints/README.md](../sprints/README.md); owner project overview is in [PROJECTS.md](PROJECTS.md).

## Active Work
- **engineering-workflow** (`main` at `ba5c88d7`, PRs `#381` & `#382` merged `2026-12-20`):
  - `2026-12-20 [DOCS]` Canonical `AGENTS.md` + `CLAUDE.md`/`GEMINI.md` shims, `.claude/skills/sprint/SKILL.md`, `docs/sprints/`, `docs/adr/`, and `scripts/check_docs_workflow.py` merged to `main`.
- **jobBricks** (`main` at `ba5c88d7`, release `ea188f0a815e1a21` activated `2026-12-20T22:32:43Z`, catalog `f378b91d`):
  - `2026-12-20 [PROD]` Sprint 3.6 `PRODUCTION_VERIFIED` (`#402`, `#403`, run `50688238170`): Expanded Bolagsverket iXBRL extraction (`operating_profit`, `equity`, `total_assets`, `personnel_costs`, `start_date`, `currency`) + 5-state accounting comparability (`mart_employer_financial_yearly`), persistent MAD statistical DQ monitoring (`raw/_state/quality_observations.jsonl` R2-synced, `12` monitors), 8-bucket mutually exclusive cross-domain coverage matrix (`9,323` resolved + `1,454` name-only = `10,777`), historical coverage & ML-readiness table, real-ad classification eval (`n=2,744`), and Data Platform Quality Workbench UI (`5,403` open IT jobs, `1,036` verified ATS boards, `71.3%` ATS link rate, `763/1,110` annual reports, `0` failed Playwright requests). See [3.6-analytics-dq-financials.md](../sprints/jobbricks/3.6-analytics-dq-financials.md).

## Open / Blockers
- **jobBricks:** Next UTC day (`2026-12-21`) scheduled enrichment/ATS poll will verify Workday 25 / Varbi 15 / Teamtailor 19 daily poll recovery and populate `jsearch_budget`; statistical DQ monitors will activate full MAD alerting automatically after 5 persisted runs (`1/5` recorded).
- **jobBricks `[USER-PENDING]`:** Bolagsverket API credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); Cloudflare D1 `0004` + OAuth/Owner Diagnostics secrets.
