# Continuity

Active multi-project handover. Replace stale lines instead of appending history (keep under ~35 lines).
Sprint history lives in [docs/sprints/README.md](../sprints/README.md); owner project overview is in [PROJECTS.md](PROJECTS.md).

## Active Work
- **engineering-workflow** (`main` at `ba5c88d7`, PRs `#381` & `#382` merged `2026-12-20`):
  - `2026-12-20 [DOCS]` Canonical `AGENTS.md` + `CLAUDE.md`/`GEMINI.md` shims, `.claude/skills/sprint/SKILL.md`, `docs/sprints/`, `docs/adr/`, and `scripts/check_docs_workflow.py` merged to `main`.
- **jobBricks** (`main` at `5beee7d9`, release `ac4790ffc5bd2ae6` activated `2026-12-21T00:22:31Z`, catalog `1d8cbaa6`):
  - `2026-12-21 [PROD]` Sprint 3.7 `PRODUCTION_VERIFIED` (`#406`, `#407`, run `50699324768`, `346/346` dbt tests): Upgraded Swedish/English role, seniority, and 5-state workplace classification (`classifier_version 3.7.0`), fixed 41.7% blank-line requirement-heading wipeout, expanded RE2-safe technology taxonomy `157→203` (synced to `taxonomy.ts`), added confidence-gated TF-IDF+LogReg fallback (`94.6%` live employer-disjoint fallback accuracy, `0` org overlap), surfaced Classification Quality + 3 new statistical DQ monitors (`observations_recorded: 3`) in Data Platform Quality, and fixed 4 frontend job-matching edge cases. See [3.7-job-intelligence-nlp.md](../sprints/jobbricks/3.7-job-intelligence-nlp.md).

## Open / Blockers
- **jobBricks:** Statistical DQ monitors (`15` checks, `3/5` observations recorded in R2) will activate full MAD alerting automatically after 2 more scheduled runs; CDN edge cache on `platform-catalog.json?v=0` refreshes automatically on TTL.
- **jobBricks `[USER-PENDING]`:** Bolagsverket API credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); Cloudflare D1 `0004` + OAuth/Owner Diagnostics secrets.
