# Continuity

Active multi-project handover. Replace stale lines instead of appending history (keep under ~35 lines).
Sprint history lives in [docs/sprints/README.md](../sprints/README.md); owner project overview is in [PROJECTS.md](PROJECTS.md).

## Active Work
- **engineering-workflow** (`main` at `4c9989dc`, PRs `#381` & `#382` merged `2026-12-20`):
  - `2026-12-20 [DOCS]` Canonical `AGENTS.md` + `CLAUDE.md`/`GEMINI.md` shims, `.claude/skills/sprint/SKILL.md`, `docs/sprints/`, `docs/adr/`, and `scripts/check_docs_workflow.py` merged to `main`.
- **jobBricks** (`main` at `4c9989dc`, release `72eadee34867f754` activated `2026-12-20T16:21:50Z`):
  - `2026-12-20 [PROD]` Sprint 3.3 `PRODUCTION_VERIFIED` (`#389`, `#390`): Workday cluster pacing & interleaving, Varbi SEO parser (`15/15` verified live, `128` jobs), 16-label error taxonomy, 7-token `completeness_evidence`, zero-dependency JSON-LD/RSS/sitemap extraction, reconciled discovery attribution (`unexplained_position_delta=0`), and live non-zero Job Growth (`5,350→5,389`, `+39` newly discovered IT jobs, `unexplained_diff=0`, `1,046` ATS boards). See [3.3-ats-reliability-career-pages.md](../sprints/jobbricks/3.3-ats-reliability-career-pages.md).

## Open / Blockers
- **jobBricks:** Next UTC day (`2026-12-21`) scheduled ATS poll will automatically re-poll the 25 Workday 429 boards, 15 Varbi boards, and 19 Teamtailor paginated boards; `1,087` eligible orgs remain in the rotating queue (~8 runs).
- **jobBricks `[USER-PENDING]`:** Bolagsverket API credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); Cloudflare D1 `0004` + OAuth/Owner Diagnostics secrets.
