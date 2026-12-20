# Continuity

Active multi-project handover. Replace stale lines instead of appending history (keep under ~35 lines).
Sprint history lives in [docs/sprints/README.md](../sprints/README.md); owner project overview is in [PROJECTS.md](PROJECTS.md).

## Active Work
- **engineering-workflow** (`main` at `d84942b5`, PRs `#381` & `#382` merged `2026-12-20`):
  - `2026-12-20 [DOCS]` Canonical `AGENTS.md` + `CLAUDE.md`/`GEMINI.md` shims, `.claude/skills/sprint/SKILL.md`, `docs/sprints/`, `docs/adr/`, and `scripts/check_docs_workflow.py` merged to `main`.
- **jobBricks** (`main` at `d84942b5`, release `e574b34187808a38` activated `2026-12-20T18:27:04Z`, catalog `ec24b79e`):
  - `2026-12-20 [PROD]` Sprint 3.5 `PRODUCTION_VERIFIED` (`#398`, `#399`, run `50662353975`): `int_job_ad_classifications.py`, Gold `mart_employer_financial_yearly` & `mart_employer_intelligence` (enforced contracts + zero-fanout/YoY DQ tests), 64-shard partitioned `employers/index.json` + `employers/shards/*.json` (`4,798` eligible employers, `850` hiring now, `1,816` proactive 0-open, `452` junior history, `742` comparable financials, `133` workforce growth, `329` revenue growth, `2,406` TED suppliers), and upgraded stack-aware Employers discovery & shareable Dossier UX (desktop & mobile Playwright `0` failed requests, `0` overflow). See [3.5-employer-intelligence.md](../sprints/jobbricks/3.5-employer-intelligence.md).

## Open / Blockers
- **jobBricks:** Next UTC day (`2026-12-21`) scheduled enrichment/ATS poll will verify Workday 25 / Varbi 15 / Teamtailor 19 daily poll recovery and populate `jsearch_budget` in `status.json`; `1,087` eligible orgs remain in the rotating queue (~8 runs).
- **jobBricks `[USER-PENDING]`:** Bolagsverket API credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); Cloudflare D1 `0004` + OAuth/Owner Diagnostics secrets.
