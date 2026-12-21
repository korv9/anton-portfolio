# Continuity

Active multi-project handover. Replace stale lines instead of appending history (keep under ~35 lines).
Sprint history lives in [docs/sprints/README.md](../sprints/README.md); owner project overview is in [PROJECTS.md](PROJECTS.md).

## Active Work
- **engineering-workflow** (`main` at `ba5c88d7`, PRs `#381` & `#382` merged `2026-12-20`):
  - `2026-12-20 [DOCS]` Canonical `AGENTS.md` + `CLAUDE.md`/`GEMINI.md` shims, `.claude/skills/sprint/SKILL.md`, `docs/sprints/`, `docs/adr/`, and `scripts/check_docs_workflow.py` merged to `main`.
- **jobBricks** (`main` at `b989adbf`, release `3515b7141f3e4001` activated `2026-12-21T18:24:28Z`, catalog `4ebc7714`):
  - `2026-12-21 [PROD]` Sprint 3.8 `PRODUCTION_VERIFIED` (`#416`, `#417`, run `50862684964`): Fixed TED/eForms SettledContract fallback (`winner_decision_date` `37.6%→96.0%`, `contract_signed_date` `31.9%→81.1%` across `8,907` awards) and multi-winner value over-attribution (`501→0` inflated notices); overhauled `fact_contract_job_match` to anchor strictly on `published_date` (`37` `strong_inferred` at `86.5%` skill overlap, `1,177` `pre_award` isolated); built reproducible employer-clustered event study (`-0.24 pp`, `95% CI [-1.49, +0.99]`, `p=0.764`; honest ML verdict `insufficient_history_and_no_lift`); published allowlisted `contract-matches.json` (`520` contracts, `24` open jobs, `1,165` baselines) into `UpcomingDetail` & `AdDetail`, synced `EmployerDossier` `section` tab to URL, and added Data Platform `Contracts` tab + Employer Brick availability (`92.5%` across `5,797` open IT ads). See [3.8-contract-job-intelligence.md](../sprints/jobbricks/3.8-contract-job-intelligence.md).
  - `2026-12-21 [PROD]` Sprint 3.7.1 `PRODUCTION_VERIFIED` (`#410`, `#411`, `2744db08`): Unified browser/in-app history stack (`router.ts`), internal `UpcomingDetail`, Employers directory/profile redesign, and sticky/mobile contextual `EmployerBrick`. See [3.7.1-employer-experience-nav.md](../sprints/jobbricks/3.7.1-employer-experience-nav.md).

## Open / Blockers
- **jobBricks:** Statistical DQ monitors (`15` checks, `3/5` observations recorded in R2) will activate full MAD alerting automatically after 2 more scheduled runs; CDN edge cache on `platform-catalog.json?v=0` refreshes automatically on TTL.
- **jobBricks `[USER-PENDING]`:** Bolagsverket API credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); Cloudflare D1 `0004` + OAuth/Owner Diagnostics secrets.
