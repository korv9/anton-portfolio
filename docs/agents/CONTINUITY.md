# Continuity

Active multi-project handover. Replace stale lines instead of appending history (keep under ~35 lines).
Sprint history lives in [docs/sprints/README.md](../sprints/README.md); owner project overview is in [PROJECTS.md](PROJECTS.md).

## Active Work
- **engineering-workflow** (`main` at `2ef037c0`, PRs `#381` & `#382` merged `2026-12-20`):
  - `2026-12-20 [DOCS]` Canonical `AGENTS.md` + `CLAUDE.md`/`GEMINI.md` shims, `.claude/skills/sprint/SKILL.md`, `docs/sprints/`, `docs/adr/`, and `scripts/check_docs_workflow.py` merged to `main`.
- **jobBricks** (`main` at `2ef037c0`, release `8dd79dae396d6e0e` activated `2026-12-20T14:37:49Z`):
  - `2026-12-20 [PROD]` Sprint 3.2 `PRODUCTION_VERIFIED` (`#385`, `#386`): rotating 150-org career-page discovery (`56` boards found / `78` polled same-day), live IT jobs `5,240→5,350` (`+110` at `0` Tavily credits), `1,000` ATS boards (`955` verified), Teamtailor RSS pagination (`+2,019` verified across 19 boards), Job Growth persistence (`snapshots_recorded=2`, `unexplained_diff=0`), and Source Health fixes. See [3.2-scheduled-discovery-completeness.md](../sprints/jobbricks/3.2-scheduled-discovery-completeness.md).

## Open / Blockers
- **jobBricks:** Ready for Sprint 3.3 planning (`/sprint next` — top candidates: ATS rate-limit pacing for `25` 429 boards + custom HTML / Nordic career-page extraction for `57+` `custom_html_no_ats` employers, plus observing the `1,237`-org rotating queue and next-day Teamtailor pagination roll-in).
- **jobBricks `[USER-PENDING]`:** Bolagsverket API credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); Cloudflare D1 `0004` + OAuth/Owner Diagnostics secrets.
