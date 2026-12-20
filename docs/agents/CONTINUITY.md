# Continuity

Active multi-project handover. Replace stale lines instead of appending history (keep under ~35 lines).
Sprint history lives in [docs/sprints/README.md](../sprints/README.md); owner project overview is in [PROJECTS.md](PROJECTS.md).

## Active Work
- **engineering-workflow** (`main` at `5e63ba15`, PRs `#381` & `#382` merged `2026-12-20`):
  - `2026-12-20 [DOCS]` Canonical `AGENTS.md` + `CLAUDE.md`/`GEMINI.md` shims, `.claude/skills/sprint/SKILL.md`, `docs/sprints/`, `docs/adr/`, and `scripts/check_docs_workflow.py` merged to `main`.
- **jobBricks** (`main` at `5e63ba15`, release `35b22590869fef53` activated `2026-12-20T12:29:18Z`):
  - `2026-12-20 [PROD]` Sprints 3.0–3.1 `PRODUCTION_VERIFIED` across `refresh-job-assistant` (`50620481005`, `50624235741`), `refresh-job-enrichment` (`50621631228`), `data-heartbeat` (`50624238239`), and live `https://antonernstsson.com/`. See [3.0-employer-discovery-ats-recovery.md](../sprints/jobbricks/3.0-employer-discovery-ats-recovery.md).

## Open / Blockers
- **jobBricks:** Ready for next sprint planning (`/sprint next` — top candidates: scheduled career-page probing of `1,404` ready domains + fixing `19` `likely_truncated_100` Teamtailor boards).
- **jobBricks `[USER-PENDING]`:** Bolagsverket API credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); Cloudflare D1 `0004` + OAuth/Owner Diagnostics secrets.
